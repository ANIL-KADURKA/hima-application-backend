import logging
from unittest.mock import patch
from uuid import uuid4

import pytest
from rest_framework.test import APIClient

from apps.authentication.dtos.authentication_dto import SessionCredentials
from apps.authentication.services.errors import InvalidProviderToken


class SuccessfulAuthenticationService:
    def __init__(self) -> None:
        self.referral_code: str | None = None

    def sign_in(
        self,
        provider: str,
        token: str,
        metadata: object,
        referral_code: str | None = None,
    ) -> SessionCredentials:
        del provider, token, metadata
        self.referral_code = referral_code
        return SessionCredentials(
            user_id=str(uuid4()),
            email="kanya@example.com",
            phone_number=None,
            full_name="Kanya User",
            session_id=str(uuid4()),
            access_token="signed-access",
            refresh_token="opaque-refresh",
            expires_in=900,
        )


class RejectedAuthenticationService:
    def sign_in(
        self,
        provider: str,
        token: str,
        metadata: object,
        referral_code: str | None = None,
    ) -> SessionCredentials:
        del provider, token, metadata, referral_code
        raise InvalidProviderToken("The provider token is invalid.")


def test_google_endpoint_returns_kanya_session_tokens(
    caplog: pytest.LogCaptureFixture,
) -> None:
    client = APIClient()
    authentication_service = SuccessfulAuthenticationService()
    with (
        caplog.at_level(logging.INFO, logger="apps.api"),
        patch(
            "apps.authentication.views.authentication_view._authentication_service",
            return_value=authentication_service,
        ),
    ):
        response = client.post(
            "/api/v1/auth/google/",
            {
                "id_token": "provider-id-token",
                "device_id": "device-1",
                "platform": "ios",
            },
            format="json",
        )

    assert response.status_code == 200
    assert response.data["token_type"] == "Bearer"
    assert response.data["refresh_token"] == "opaque-refresh"
    assert response.data["user"]["email"] == "kanya@example.com"
    assert "Authentication request received" in caplog.text
    assert "Request payload received" in caplog.text
    assert "fields=('id_token', 'device_id', 'platform')" in caplog.text
    assert (
        "Serializer validation succeeded serializer=SignInRequestSerializer"
        in caplog.text
    )
    assert (
        "Serializer representation succeeded serializer=AuthenticatedUserSerializer"
    ) in caplog.text
    assert (
        "Serializer validation succeeded serializer=TokenResponseSerializer"
        in caplog.text
    )
    assert "provider-id-token" not in caplog.text
    assert "signed-access" not in caplog.text
    assert "opaque-refresh" not in caplog.text
    assert authentication_service.referral_code is None


def test_firebase_endpoint_forwards_referral_code_to_authentication_service() -> None:
    client = APIClient()
    authentication_service = SuccessfulAuthenticationService()
    with patch(
        "apps.authentication.views.authentication_view._authentication_service",
        return_value=authentication_service,
    ):
        response = client.post(
            "/api/v1/auth/firebase/",
            {
                "id_token": "provider-id-token",
                "device_id": "device-1",
                "referral_code": "WFPQ9618",
            },
            format="json",
        )

    assert response.status_code == 200
    assert authentication_service.referral_code == "WFPQ9618"


def test_google_endpoint_rejects_invalid_provider_token() -> None:
    client = APIClient()
    with patch(
        "apps.authentication.views.authentication_view._authentication_service",
        return_value=RejectedAuthenticationService(),
    ):
        response = client.post(
            "/api/v1/auth/google/",
            {"id_token": "invalid", "device_id": "device-1"},
            format="json",
        )

    assert response.status_code == 401
    assert response.data == {
        "error": {
            "code": "invalid_provider_token",
            "message": "The provider token is invalid.",
            "details": None,
        }
    }


def test_validation_errors_use_the_shared_error_response(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.INFO, logger="apps.api"):
        response = APIClient().post(
            "/api/v1/auth/google/",
            {"device_id": "device-1"},
            format="json",
        )

    assert response.status_code == 400
    assert response.data["error"]["code"] == "validation_error"
    assert response.data["error"]["message"] == "Request validation failed."
    assert "id_token" in response.data["error"]["details"]
    assert (
        "Serializer validation failed serializer=SignInRequestSerializer" in caplog.text
    )
    assert "error_fields=('id_token',)" in caplog.text


def test_unexpected_api_errors_are_sanitized_and_logged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    client = APIClient(raise_request_exception=False)
    with (
        caplog.at_level(logging.ERROR, logger="apps.api"),
        patch(
            "apps.authentication.views.authentication_view._authentication_service",
            side_effect=RuntimeError("sensitive provider payload"),
        ),
    ):
        response = client.post(
            "/api/v1/auth/google/",
            {"id_token": "provider-id-token", "device_id": "device-1"},
            format="json",
        )

    assert response.status_code == 500
    assert response.data == {
        "error": {
            "code": "internal_server_error",
            "message": "An internal server error occurred.",
            "details": None,
        }
    }
    assert "sensitive provider payload" not in response.content.decode()
    assert "RuntimeError" in caplog.text
