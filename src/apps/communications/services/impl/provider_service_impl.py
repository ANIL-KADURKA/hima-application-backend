import logging
from dataclasses import dataclass
from datetime import timedelta

from django.conf import settings
from django.utils import timezone
from rest_framework.exceptions import APIException, NotFound

from apps.communications.models import (
    CommunicationCapability,
    CommunicationProviderCapability,
    CommunicationProviderConfig,
    CommunicationProviderRoute,
)
from apps.communications.services.errors import CommunicationProviderUnavailable
from apps.communications.services.impl.agora_provider_impl import AgoraProvider
from apps.communications.services.impl.daily_provider_impl import DailyProvider
from apps.communications.services.interface.provider_interface import (
    CommunicationProvider,
)

logger = logging.getLogger("apps.api")


@dataclass(frozen=True)
class ProviderToken:
    provider_code: str
    token: str
    expires_in: int
    app_id: str
    room_name: str | None = None
    room_url: str | None = None


class CommunicationProviderService:
    def __init__(
        self,
        providers: dict[str, CommunicationProvider] | None = None,
    ) -> None:
        self._providers = providers or {
            "agora": AgoraProvider(),
            "daily": DailyProvider(),
        }

    def create_room_and_token(
        self,
        *,
        capability: str,
        session_id: str,
        account: str,
        display_name: str,
        role: str,
        media_type: str,
        can_publish: bool,
        max_participants: int,
    ) -> ProviderToken:
        provider, config = self._configured_provider(capability)
        credentials = self._credentials(config)
        room_expiration = timezone.now() + timedelta(
            seconds=settings.DAILY_ROOM_TTL_SECONDS
        )
        room = provider.create_room(
            app_id=credentials[0],
            secret=credentials[1],
            room_name=session_id,
            expires_at=room_expiration,
            max_participants=max_participants,
        )
        try:
            return self._create_meeting_token(
                provider,
                config,
                credentials,
                room.external_room_id,
                room.room_url,
                account,
                display_name,
                role,
                media_type,
                can_publish,
            )
        except APIException:
            try:
                provider.delete_room(
                    app_id=credentials[0],
                    secret=credentials[1],
                    room_name=room.external_room_id,
                )
            except APIException:
                logger.exception(
                    "Provider room cleanup failed provider=%s room=%s",
                    provider.code,
                    room.external_room_id,
                )
            raise

    def create_token_for_room(
        self,
        *,
        capability: str,
        provider_code: str,
        room_name: str,
        room_url: str | None,
        account: str,
        display_name: str,
        role: str,
        media_type: str,
        can_publish: bool,
    ) -> ProviderToken:
        provider, config = self._configured_provider(capability, provider_code)
        return self._create_meeting_token(
            provider,
            config,
            self._credentials(config),
            room_name,
            room_url,
            account,
            display_name,
            role,
            media_type,
            can_publish,
        )

    def delete_room(
        self, *, capability: str, provider_code: str, room_name: str
    ) -> None:
        provider, config = self._configured_provider(capability, provider_code)
        app_id, secret = self._credentials(config)
        provider.delete_room(app_id=app_id, secret=secret, room_name=room_name)

    def create_rtc_token(
        self, *, capability: str, account: str, channel: str, can_publish: bool
    ) -> ProviderToken:
        provider, config = self._configured_provider(capability)
        app_id, secret = self._credentials(config)
        token = provider.create_rtc_token(
            app_id=app_id,
            secret=secret,
            account=account,
            channel=channel,
            can_publish=can_publish,
        )
        ttl = (
            settings.DAILY_MEETING_TOKEN_TTL_SECONDS
            if provider.code == "daily"
            else settings.AGORA_TOKEN_TTL_SECONDS
        )
        return ProviderToken(
            provider.code,
            token,
            ttl,
            app_id,
        )

    def create_chat_token(self, *, account: str) -> ProviderToken:
        provider, config = self._configured_provider(CommunicationCapability.CHAT)
        app_id, secret = self._credentials(config)
        return ProviderToken(
            provider.code,
            provider.create_chat_token(
                app_id=app_id,
                secret=secret,
                account=account,
            ),
            settings.AGORA_TOKEN_TTL_SECONDS,
            app_id,
        )

    def _configured_provider(
        self, capability: str, provider_code: str | None = None
    ) -> tuple[CommunicationProvider, CommunicationProviderConfig]:
        if provider_code is None:
            route = (
                CommunicationProviderRoute.objects.select_related("provider")
                .filter(
                    environment=settings.KANYA_ENVIRONMENT,
                    capability=capability,
                    is_enabled=True,
                    provider__is_active=True,
                )
                .first()
            )
            if route is None:
                raise NotFound("No active provider route is configured.")
            provider_code = str(route.provider.code)
        provider = self._providers.get(provider_code)
        if provider is None:
            raise CommunicationProviderUnavailable(
                f"Provider '{provider_code}' has no installed adapter."
            )
        config = CommunicationProviderConfig.objects.filter(
            provider__code=provider_code,
            provider__is_active=True,
            environment=settings.KANYA_ENVIRONMENT,
            is_active=True,
        ).first()
        if config is None:
            raise CommunicationProviderUnavailable(
                "The active provider has no application configuration."
            )
        app_identifier = (
            config.app_identifier or settings.DAILY_DOMAIN
            if provider_code == "daily"
            else config.app_identifier
        )
        if not app_identifier:
            raise CommunicationProviderUnavailable(
                "The active provider has no application identifier configured."
            )
        if not CommunicationProviderCapability.objects.filter(
            provider=config.provider,
            capability=capability,
            is_supported=True,
        ).exists():
            raise CommunicationProviderUnavailable(
                f"Provider '{provider_code}' does not support '{capability}'."
            )
        if provider_code == "daily" and config.app_identifier != app_identifier:
            config.app_identifier = app_identifier
        return provider, config

    def _credentials(self, config: CommunicationProviderConfig) -> tuple[str, str]:
        app_id = (
            config.app_identifier or settings.DAILY_DOMAIN
            if config.provider.code == "daily"
            else config.app_identifier or ""
        )
        known_secrets = {
            "AGORA_APP_CERTIFICATE": settings.AGORA_APP_CERTIFICATE,
            "DAILY_API_KEY": settings.DAILY_API_KEY,
        }
        secret = known_secrets.get(config.secret_reference or "", "")
        if not app_id or not secret:
            raise CommunicationProviderUnavailable(
                f"Provider '{config.provider.code}' credentials are not configured."
            )
        return app_id, secret

    @staticmethod
    def _create_meeting_token(
        provider: CommunicationProvider,
        config: CommunicationProviderConfig,
        credentials: tuple[str, str],
        room_name: str,
        room_url: str | None,
        account: str,
        display_name: str,
        role: str,
        media_type: str,
        can_publish: bool,
    ) -> ProviderToken:
        ttl = (
            settings.DAILY_MEETING_TOKEN_TTL_SECONDS
            if provider.code == "daily"
            else settings.AGORA_TOKEN_TTL_SECONDS
        )
        if not 1 <= ttl <= 86400:
            raise CommunicationProviderUnavailable(
                "Meeting token lifetime must be between 1 and 86400 seconds."
            )
        token_expiration = timezone.now() + timedelta(seconds=ttl)
        token = provider.create_meeting_token(
            app_id=credentials[0],
            secret=credentials[1],
            account=account,
            display_name=display_name,
            room_name=room_name,
            role=role,
            media_type=media_type,
            can_publish=can_publish,
            expires_at=token_expiration,
        )
        return ProviderToken(
            provider_code=provider.code,
            token=token,
            expires_in=ttl,
            app_id=config.app_identifier or settings.DAILY_DOMAIN,
            room_name=room_name,
            room_url=room_url,
        )
