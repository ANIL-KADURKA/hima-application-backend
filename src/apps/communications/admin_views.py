import logging

from django.conf import settings
from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import AuthenticationFailed, NotFound, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.authentication.authentication import SessionTokenAuthentication
from apps.communications.admin_serializers import (
    AdminProviderListResponseSerializer,
    DailyProviderConfigSerializer,
    ProviderCapabilitySerializer,
    ProviderConfigResponseSerializer,
    ProviderConfigSerializer,
    ProviderRouteResponseSerializer,
    ProviderRouteSerializer,
)
from apps.communications.models import (
    CommunicationProvider,
    CommunicationProviderCapability,
    CommunicationProviderConfig,
    CommunicationProviderRoute,
)
from apps.users.models import User
from apps.users.permissions import CanConfigureCommunications, IsAdminUser

logger = logging.getLogger("apps.api")


def _secret_is_configured(secret_reference: str | None) -> bool:
    return bool(
        {
            "AGORA_APP_CERTIFICATE": settings.AGORA_APP_CERTIFICATE,
            "DAILY_API_KEY": settings.DAILY_API_KEY,
        }.get(secret_reference or "", "")
    )


def _admin_user(request: Request) -> User:
    if not isinstance(request.user, User):
        raise AuthenticationFailed("Authentication is required.")
    return request.user


class AdminCommunicationProvidersView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [
        IsAuthenticated,
        IsAdminUser,
        CanConfigureCommunications,
    ]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "communications"

    @extend_schema(
        summary="List configured communication providers and routes",
        responses=AdminProviderListResponseSerializer,
        tags=["admin"],
    )
    def get(self, request: Request) -> Response:
        del request
        environment = settings.KANYA_ENVIRONMENT
        providers = CommunicationProvider.objects.order_by("code")
        configs = {
            config.provider.pk: config
            for config in CommunicationProviderConfig.objects.filter(
                environment=environment
            )
        }
        routes = list(
            CommunicationProviderRoute.objects.filter(environment=environment)
            .select_related("provider")
            .order_by("capability")
        )
        return Response(
            {
                "environment": environment,
                "providers": [
                    {
                        "code": provider.code,
                        "name": provider.name,
                        "is_active": provider.is_active,
                        "config": (
                            {
                                "app_identifier": config.app_identifier,
                                "secret_reference": config.secret_reference,
                                "secret_configured": _secret_is_configured(
                                    config.secret_reference
                                ),
                                "is_active": config.is_active,
                            }
                            if (config := configs.get(provider.pk)) is not None
                            else None
                        ),
                    }
                    for provider in providers
                ],
                "routes": [
                    {
                        "capability": route.capability,
                        "provider_code": route.provider.code,
                        "is_enabled": route.is_enabled,
                    }
                    for route in routes
                ],
            }
        )


class AdminCommunicationProviderConfigView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [
        IsAuthenticated,
        IsAdminUser,
        CanConfigureCommunications,
    ]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "communications"

    @extend_schema(
        summary="Configure a communication provider",
        request=ProviderConfigSerializer,
        responses=ProviderConfigResponseSerializer,
        tags=["admin"],
    )
    def put(self, request: Request, provider_code: str) -> Response:
        admin = _admin_user(request)
        if provider_code not in {"agora", "daily"}:
            raise NotFound("Provider adapter not found.")
        serializer = (
            ProviderConfigSerializer(data=request.data)
            if provider_code == "agora"
            else DailyProviderConfigSerializer(data=request.data)
        )
        serializer.is_valid(raise_exception=True)
        provider, _ = CommunicationProvider.objects.get_or_create(
            code=provider_code,
            defaults={"name": "Agora" if provider_code == "agora" else "Daily.co"},
        )
        app_identifier = (
            serializer.validated_data["app_identifier"]
            if provider_code == "agora"
            else serializer.validated_data.get("domain", settings.DAILY_DOMAIN)
        )
        if not app_identifier:
            raise ValidationError(
                "Set DAILY_DOMAIN or provide a domain in this configuration request."
            )
        config, _ = CommunicationProviderConfig.objects.update_or_create(
            provider=provider,
            environment=settings.KANYA_ENVIRONMENT,
            defaults={
                "app_identifier": app_identifier,
                "secret_reference": serializer.validated_data["secret_reference"],
                "is_active": serializer.validated_data["is_active"],
            },
        )
        logger.info(
            "Admin updated communication provider config actor_id=%s "
            "provider=%s environment=%s",
            admin.pk,
            provider.code,
            settings.KANYA_ENVIRONMENT,
        )
        return Response(
            {
                "provider_code": provider.code,
                "environment": config.environment,
                "app_identifier": config.app_identifier,
                "secret_reference": config.secret_reference,
                "secret_configured": _secret_is_configured(config.secret_reference),
                "is_active": config.is_active,
            }
        )


class AdminCommunicationProviderRouteView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [
        IsAuthenticated,
        IsAdminUser,
        CanConfigureCommunications,
    ]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "communications"

    @extend_schema(
        summary="Set the provider route for a communication capability",
        request=ProviderRouteSerializer,
        responses=ProviderRouteResponseSerializer,
        tags=["admin"],
    )
    def put(self, request: Request, capability: str) -> Response:
        admin = _admin_user(request)
        capability_serializer = ProviderCapabilitySerializer(
            data={"capability": capability}
        )
        capability_serializer.is_valid(raise_exception=True)
        capability = capability_serializer.validated_data["capability"]
        serializer = ProviderRouteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        provider_code = serializer.validated_data["provider_code"]
        provider = CommunicationProvider.objects.filter(
            code=provider_code, is_active=True
        ).first()
        if (
            provider is None
            or not CommunicationProviderCapability.objects.filter(
                provider=provider,
                capability=capability,
                is_supported=True,
            ).exists()
        ):
            raise NotFound("Provider is not configured.")
        route, _ = CommunicationProviderRoute.objects.update_or_create(
            environment=settings.KANYA_ENVIRONMENT,
            capability=capability,
            defaults={
                "provider": provider,
                "is_enabled": serializer.validated_data["is_enabled"],
            },
        )
        logger.info(
            "Admin updated communication provider route actor_id=%s "
            "capability=%s provider=%s",
            admin.pk,
            capability,
            provider.code,
        )
        return Response(
            {
                "capability": route.capability,
                "provider_code": route.provider.code,
                "environment": route.environment,
                "is_enabled": route.is_enabled,
            }
        )
