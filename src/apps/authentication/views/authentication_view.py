import logging
from collections.abc import Mapping

from drf_spectacular.extensions import OpenApiAuthenticationExtension
from drf_spectacular.utils import (
    OpenApiExample,
    OpenApiResponse,
    extend_schema,
    extend_schema_view,
)
from rest_framework import serializers
from rest_framework.exceptions import (
    APIException,
    AuthenticationFailed,
    PermissionDenied,
    Throttled,
    ValidationError,
)
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.authentication.authentication import SessionTokenAuthentication
from apps.authentication.daos.impl.django_authentication_dao import (
    DjangoAuthenticationDAO,
)
from apps.authentication.dtos.authentication_dto import (
    AuthProviderName,
    SessionCredentials,
    SessionMetadata,
)
from apps.authentication.models import (
    AdminCredential,
    LoginHistory,
    LoginMethod,
    UserSession,
)
from apps.authentication.serializers.authentication_serializer import (
    AdminSessionSerializer,
    AdminSignInRequestSerializer,
    RefreshRequestSerializer,
    SignInRequestSerializer,
    TokenResponseSerializer,
)
from apps.authentication.services.errors import (
    AccountUnavailable,
    IdentityLinkConflict,
    IdentityProviderUnavailable,
    InvalidProviderToken,
    InvalidReferralCode,
    ProviderNotConfigured,
    RefreshTokenRejected,
    SuspendedAccount,
)
from apps.authentication.services.impl.authentication_service_impl import (
    AuthenticationServiceImpl,
)
from apps.authentication.services.impl.firebase_identity_verifier_impl import (
    FirebaseIdentityTokenVerifierImpl,
)
from apps.authentication.services.impl.google_identity_verifier_impl import (
    GoogleIdentityTokenVerifierImpl,
)
from apps.authentication.support_authentication import issue_support_token
from apps.authentication.utils.admin_throttle import admin_sign_in_retry_after
from apps.core.serializers import ErrorResponseSerializer
from apps.users.models import User
from apps.users.permissions import IsAdminUser
from apps.users.serializers.user_serializer import AuthenticatedUserSerializer

logger = logging.getLogger("apps.api")


def _log_request_payload[SerializerData](
    request: Request,
    serializer: serializers.Serializer[SerializerData],
) -> None:
    payload = serializer.initial_data
    expected_fields = tuple(serializer.fields)
    if isinstance(payload, Mapping):
        present_fields = tuple(field for field in expected_fields if field in payload)
        unknown_field_count = max(len(payload) - len(present_fields), 0)
        logger.info(
            "Request payload received method=%s path=%s serializer=%s "
            "fields=%s unknown_field_count=%s",
            request.method,
            request.path,
            type(serializer).__name__,
            present_fields,
            unknown_field_count,
        )
    else:
        logger.info(
            "Request payload received method=%s path=%s serializer=%s payload_type=%s",
            request.method,
            request.path,
            type(serializer).__name__,
            type(payload).__name__,
        )


def _validation_error_fields(
    detail: object,
    serializer_fields: tuple[str, ...],
) -> tuple[str, ...]:
    if isinstance(detail, Mapping):
        field_errors = tuple(field for field in serializer_fields if field in detail)
        if "non_field_errors" in detail:
            return (*field_errors, "non_field_errors")
        return field_errors
    return ("non_field_errors",)


def _validate_serializer[SerializerData](
    serializer: serializers.Serializer[SerializerData],
) -> None:
    serializer_name = type(serializer).__name__
    serializer_fields = tuple(serializer.fields)
    logger.info(
        "Serializer validation started serializer=%s fields=%s",
        serializer_name,
        serializer_fields,
    )
    try:
        serializer.is_valid(raise_exception=True)
    except ValidationError as error:
        logger.info(
            "Serializer validation failed serializer=%s error_fields=%s",
            serializer_name,
            _validation_error_fields(error.detail, serializer_fields),
        )
        raise
    logger.info(
        "Serializer validation succeeded serializer=%s validated_fields=%s",
        serializer_name,
        tuple(serializer.validated_data),
    )


_TOKEN_RESPONSE_EXAMPLE = OpenApiExample(
    "KANYA session tokens",
    value={
        "token_type": "Bearer",  # nosec B105
        "access_token": "<kanya-access-token>",  # nosec B105
        "refresh_token": "<one-time-refresh-token>",  # nosec B105
        "expires_in": 900,
        "session_id": "2f9f136c-558b-4c1c-9947-bc490dd8e813",
        "user": {
            "id": "09da468f-08cf-4e50-89b7-15e8169c42e2",
            "full_name": "Alex User",
            "email": "alex@example.com",
            "phone_number": None,
        },
    },
    response_only=True,
)

_SIGN_IN_REQUEST_EXAMPLE = OpenApiExample(
    "Sign-in request",
    value={
        "id_token": "<provider-id-token>",  # nosec B105
        "device_id": "device-123",
        "device_name": "Alex's phone",
        "platform": "ios",
        "app_version": "1.0.0",
        "referral_code": "WFPQ9618",
    },
    request_only=True,
)


class IdentityProviderUnavailableAPIException(APIException):
    status_code = 503
    default_detail = "Identity provider verification is temporarily unavailable."
    default_code = "identity_provider_unavailable"


class IdentityLinkConflictAPIException(APIException):
    status_code = 409
    default_detail = "The verified identity conflicts with an existing account."
    default_code = "identity_link_conflict"


class InvalidProviderTokenAPIException(APIException):
    status_code = 401
    default_detail = "The provider ID token is invalid or expired."
    default_code = "invalid_provider_token"


class SessionTokenAuthenticationScheme(OpenApiAuthenticationExtension):  # type: ignore[no-untyped-call]
    target_class = "apps.authentication.authentication.SessionTokenAuthentication"
    name = "bearerAuth"

    def get_security_definition(self, auto_schema: object) -> dict[str, str]:
        del auto_schema
        return {
            "type": "http",
            "scheme": "bearer",
            "bearerFormat": "KANYA access token",
        }


def _authentication_service() -> AuthenticationServiceImpl:
    return AuthenticationServiceImpl(
        dao=DjangoAuthenticationDAO(),
        google_verifier=GoogleIdentityTokenVerifierImpl(),
        firebase_verifier=FirebaseIdentityTokenVerifierImpl(),
    )


def _session_metadata(
    request: Request,
    validated_data: dict[str, str],
) -> SessionMetadata:
    remote_addr = request.META.get("REMOTE_ADDR")
    user_agent = request.headers.get("User-Agent")
    return SessionMetadata(
        device_id=validated_data["device_id"],
        device_name=validated_data.get("device_name"),
        platform=validated_data.get("platform"),
        app_version=validated_data.get("app_version"),
        ip_address=remote_addr if isinstance(remote_addr, str) else None,
        user_agent=user_agent,
    )


def _token_response(credentials: SessionCredentials) -> Response:
    user_serializer = AuthenticatedUserSerializer(
        {
            "id": credentials.user_id,
            "full_name": credentials.full_name,
            "email": credentials.email,
            "phone_number": credentials.phone_number,
        }
    )
    logger.info(
        "Serializer representation started serializer=AuthenticatedUserSerializer"
    )
    user_data = user_serializer.data
    logger.info(
        "Serializer representation succeeded serializer=AuthenticatedUserSerializer "
        "fields=%s",
        tuple(user_data),
    )
    body = {
        "token_type": "Bearer",  # nosec B105
        "access_token": credentials.access_token,
        "refresh_token": credentials.refresh_token,
        "expires_in": credentials.expires_in,
        "session_id": credentials.session_id,
        "user": user_data,
    }
    serializer = TokenResponseSerializer(data=body)
    _validate_serializer(serializer)
    return Response(serializer.validated_data)


class ProviderSignInView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    provider: AuthProviderName

    @extend_schema(
        summary="Sign in with an identity provider",
        description=(
            "Exchange a Google or Firebase ID token for a KANYA access token and "
            "refresh token. Firebase phone OTP is completed by the client; send "
            "the resulting Firebase ID token here, not the SMS code. The refresh "
            "token is single-use and must be replaced after each successful refresh."
        ),
        request=SignInRequestSerializer,
        responses={
            200: TokenResponseSerializer,
            400: OpenApiResponse(
                response=ErrorResponseSerializer,
                description="Request validation failed.",
            ),
            401: OpenApiResponse(
                response=ErrorResponseSerializer,
                description="The provider ID token is invalid or expired.",
            ),
            403: OpenApiResponse(
                response=ErrorResponseSerializer,
                description="The KANYA account is inactive or unavailable.",
            ),
            409: OpenApiResponse(
                response=ErrorResponseSerializer,
                description="Verified identity details conflict with an account.",
            ),
            503: OpenApiResponse(
                response=ErrorResponseSerializer,
                description="The provider is unavailable or not configured.",
            ),
            500: OpenApiResponse(
                response=ErrorResponseSerializer,
                description="An unexpected server error occurred.",
            ),
        },
        examples=[_SIGN_IN_REQUEST_EXAMPLE, _TOKEN_RESPONSE_EXAMPLE],
        tags=["authentication"],
    )
    def post(self, request: Request) -> Response:
        logger.info(
            "Authentication request received method=%s path=%s provider=%s",
            request.method,
            request.path,
            self.provider,
        )
        serializer = SignInRequestSerializer(data=request.data)
        _log_request_payload(request, serializer)
        _validate_serializer(serializer)
        logger.info(
            "Authentication service started operation=sign_in provider=%s",
            self.provider,
        )
        try:
            credentials = _authentication_service().sign_in(
                provider=self.provider,
                token=serializer.validated_data["id_token"],
                metadata=_session_metadata(request, serializer.validated_data),
                referral_code=serializer.validated_data.get("referral_code"),
            )
        except InvalidReferralCode as error:
            logger.info(
                "Authentication service failed operation=sign_in provider=%s error=%s",
                self.provider,
                type(error).__name__,
            )
            raise ValidationError({"referral_code": str(error)}) from error
        except InvalidProviderToken as error:
            logger.info(
                "Authentication service failed operation=sign_in provider=%s error=%s",
                self.provider,
                type(error).__name__,
            )
            raise InvalidProviderTokenAPIException(str(error)) from error
        except SuspendedAccount as error:
            return Response(
                {
                    "error": {
                        "code": "account_suspended",
                        "message": str(error),
                        "details": {"support_token": issue_support_token(error.user)},
                    }
                },
                status=403,
                headers={"Cache-Control": "no-store"},
            )
        except AccountUnavailable as error:
            logger.info(
                "Authentication service failed operation=sign_in provider=%s error=%s",
                self.provider,
                type(error).__name__,
            )
            raise PermissionDenied(str(error)) from error
        except IdentityLinkConflict as error:
            logger.info(
                "Authentication service failed operation=sign_in provider=%s error=%s",
                self.provider,
                type(error).__name__,
            )
            raise IdentityLinkConflictAPIException(str(error)) from error
        except (IdentityProviderUnavailable, ProviderNotConfigured) as error:
            logger.info(
                "Authentication service failed operation=sign_in provider=%s error=%s",
                self.provider,
                type(error).__name__,
            )
            raise IdentityProviderUnavailableAPIException(str(error)) from error
        logger.info(
            "Authentication service succeeded operation=sign_in provider=%s",
            self.provider,
        )
        return _token_response(credentials)


@extend_schema_view(
    post=extend_schema(
        summary="Sign in with Google",
        description=(
            "Verify a Google ID token whose audience matches GOOGLE_CLIENT_ID, "
            "then create a KANYA session."
        ),
    )
)
class GoogleSignInView(ProviderSignInView):
    provider: AuthProviderName = "google"


class AdminSessionView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated, IsAdminUser]

    @extend_schema(responses=AdminSessionSerializer, tags=["admin"])
    def get(self, request: Request) -> Response:
        session = request.auth
        user = request.user
        if (
            not isinstance(user, User)
            or not isinstance(session, UserSession)
            or not LoginHistory.objects.filter(
                session=session, login_method=LoginMethod.ADMIN_PASSWORD
            ).exists()
        ):
            raise PermissionDenied("Sign in with your admin credentials.")
        credential = AdminCredential.objects.filter(user=user).first()
        if credential is None:
            raise PermissionDenied("Admin access is required.")
        return Response(
            AdminSessionSerializer(
                {
                    "id": str(user.pk),
                    "full_name": user.full_name,
                    "email": user.email,
                    "phone_number": user.phone_number,
                    "username": credential.username,
                }
            ).data
        )


@extend_schema_view(
    post=extend_schema(
        summary="Sign in with Firebase phone authentication",
        description=(
            "Verify the Firebase ID token issued after the client completes "
            "Firebase SMS/OTP sign-in, then create a KANYA session."
        ),
    )
)
class FirebasePhoneSignInView(ProviderSignInView):
    provider: AuthProviderName = "firebase_phone"


class InvalidAdminCredentials(APIException):
    status_code = 401
    default_code = "invalid_admin_credentials"
    default_detail = "Incorrect username or password."


class AdminPasswordSignInView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "admin_password_sign_in"

    @extend_schema(
        summary="Sign in as a provisioned admin",
        request=AdminSignInRequestSerializer,
        responses={200: TokenResponseSerializer, 401: ErrorResponseSerializer},
        tags=["admin"],
    )
    def post(self, request: Request) -> Response:
        serializer = AdminSignInRequestSerializer(data=request.data)
        _validate_serializer(serializer)
        data = serializer.validated_data
        retry_after = admin_sign_in_retry_after(data["username"])
        if retry_after:
            raise Throttled(wait=retry_after)
        try:
            credentials = _authentication_service().sign_in_admin(
                data["username"],
                data["password"],
                _session_metadata(
                    request, {"device_id": data["device_id"], "platform": "web"}
                ),
            )
        except AccountUnavailable as error:
            raise InvalidAdminCredentials() from error
        return _token_response(credentials)


class RefreshTokenView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(
        summary="Rotate a KANYA refresh token",
        description=(
            "Exchange a valid refresh token for a new access token and a new "
            "single-use refresh token. The submitted refresh token is invalidated."
        ),
        request=RefreshRequestSerializer,
        responses={
            200: TokenResponseSerializer,
            400: OpenApiResponse(
                response=ErrorResponseSerializer,
                description="Request validation failed.",
            ),
            401: OpenApiResponse(
                response=ErrorResponseSerializer,
                description="The refresh token is invalid, expired, or revoked.",
            ),
            500: OpenApiResponse(
                response=ErrorResponseSerializer,
                description="An unexpected server error occurred.",
            ),
        },
        examples=[
            OpenApiExample(
                "Refresh request",
                value={"refresh_token": "<one-time-refresh-token>"},  # nosec B105
                request_only=True,
            ),
            _TOKEN_RESPONSE_EXAMPLE,
        ],
        tags=["authentication"],
    )
    def post(self, request: Request) -> Response:
        logger.info(
            "Authentication request received method=%s path=%s operation=refresh",
            request.method,
            request.path,
        )
        serializer = RefreshRequestSerializer(data=request.data)
        _log_request_payload(request, serializer)
        _validate_serializer(serializer)
        logger.info("Authentication service started operation=refresh")
        try:
            credentials = _authentication_service().refresh(
                serializer.validated_data["refresh_token"]
            )
        except RefreshTokenRejected as error:
            logger.info(
                "Authentication service failed operation=refresh error=%s",
                type(error).__name__,
            )
            raise AuthenticationFailed(str(error)) from error
        logger.info("Authentication service succeeded operation=refresh")
        return _token_response(credentials)


class LogoutView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Revoke the current KANYA session",
        description="Revoke the session associated with the supplied bearer token.",
        request=None,
        responses={
            204: OpenApiResponse(description="Session revoked."),
            401: OpenApiResponse(
                response=ErrorResponseSerializer,
                description="The access token is missing, invalid, or expired.",
            ),
            500: OpenApiResponse(
                response=ErrorResponseSerializer,
                description="An unexpected server error occurred.",
            ),
        },
        tags=["authentication"],
    )
    def post(self, request: Request) -> Response:
        session = request.auth
        if not isinstance(session, UserSession):
            raise AuthenticationFailed("A valid KANYA session is required.")
        user = request.user
        if not isinstance(user, User):
            raise AuthenticationFailed("Authentication is required.")
        _authentication_service().logout(str(session.pk), str(user.pk))
        return Response(status=204)
