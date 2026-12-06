import pytest
from django.test import override_settings

from apps.communications.services.errors import CommunicationProviderUnavailable
from apps.communications.services.impl.agora_provider_impl import AgoraProvider


@override_settings(
    AGORA_APP_CERTIFICATE="abcdef0123456789abcdef0123456789",
    AGORA_TOKEN_TTL_SECONDS=300,
)
def test_agora_builds_rtc_and_chat_tokens() -> None:
    provider = AgoraProvider()
    rtc_token = provider.create_rtc_token(
        app_id="0123456789abcdef0123456789abcdef",
        secret="abcdef0123456789abcdef0123456789",
        account="user-1",
        channel="call-1",
        can_publish=True,
    )
    chat_token = provider.create_chat_token(
        app_id="0123456789abcdef0123456789abcdef",
        secret="abcdef0123456789abcdef0123456789",
        account="user-1",
    )

    assert rtc_token.startswith("006")
    assert chat_token.startswith("006")


@override_settings(
    AGORA_APP_CERTIFICATE="",
    AGORA_TOKEN_TTL_SECONDS=300,
)
def test_agora_rejects_missing_credentials() -> None:
    with pytest.raises(CommunicationProviderUnavailable):
        AgoraProvider().create_rtc_token(
            app_id="",
            secret="",
            account="user-1",
            channel="call-1",
            can_publish=False,
        )


@override_settings(
    AGORA_APP_CERTIFICATE="abcdef0123456789abcdef0123456789",
    AGORA_TOKEN_TTL_SECONDS=86401,
)
def test_agora_rejects_token_lifetimes_over_one_day() -> None:
    with pytest.raises(CommunicationProviderUnavailable):
        AgoraProvider().create_chat_token(
            app_id="0123456789abcdef0123456789abcdef",
            secret="abcdef0123456789abcdef0123456789",
            account="user-1",
        )
