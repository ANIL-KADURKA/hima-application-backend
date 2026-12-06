import time
from datetime import datetime

from agora_token_builder.RtcTokenBuilder import (  # type: ignore[import-untyped]
    Role_Publisher,
    Role_Subscriber,
    RtcTokenBuilder,
)
from agora_token_builder.RtmTokenBuilder import (  # type: ignore[import-untyped]
    Role_Rtm_User,
    RtmTokenBuilder,
)
from django.conf import settings

from apps.communications.services.errors import CommunicationProviderUnavailable
from apps.communications.services.interface.provider_interface import ProviderRoom


def _require_token(token: object, token_type: str) -> str:
    if not isinstance(token, str) or not token:
        raise CommunicationProviderUnavailable(
            f"Agora failed to create a {token_type} token."
        )
    return token


class AgoraProvider:
    code = "agora"

    def create_room(
        self,
        *,
        app_id: str,
        secret: str,
        room_name: str,
        expires_at: datetime,
        max_participants: int,
    ) -> ProviderRoom:
        del expires_at, max_participants
        if not app_id or not secret:
            raise CommunicationProviderUnavailable()
        return ProviderRoom(external_room_id=room_name, room_url=None)

    def create_meeting_token(
        self,
        *,
        app_id: str,
        secret: str,
        account: str,
        display_name: str,
        room_name: str,
        role: str,
        media_type: str,
        can_publish: bool,
        expires_at: datetime,
    ) -> str:
        del display_name, role, media_type, expires_at
        return self.create_rtc_token(
            app_id=app_id,
            secret=secret,
            account=account,
            channel=room_name,
            can_publish=can_publish,
        )

    def delete_room(self, *, app_id: str, secret: str, room_name: str) -> None:
        del room_name
        if not app_id or not secret:
            raise CommunicationProviderUnavailable()

    def create_rtc_token(
        self,
        *,
        app_id: str,
        secret: str,
        account: str,
        channel: str,
        can_publish: bool,
    ) -> str:
        if not app_id or not secret:
            raise CommunicationProviderUnavailable()
        token = RtcTokenBuilder.buildTokenWithAccount(
            app_id,
            secret,
            channel,
            account,
            Role_Publisher if can_publish else Role_Subscriber,
            self._expiry(),
        )
        return _require_token(token, "RTC")

    def create_chat_token(self, *, app_id: str, secret: str, account: str) -> str:
        if not app_id or not secret:
            raise CommunicationProviderUnavailable()
        token = RtmTokenBuilder.buildToken(
            app_id,
            secret,
            account,
            Role_Rtm_User,
            self._expiry(),
        )
        return _require_token(token, "Chat")

    @staticmethod
    def _expiry() -> int:
        ttl = settings.AGORA_TOKEN_TTL_SECONDS
        if not 1 <= ttl <= 86400:
            raise CommunicationProviderUnavailable(
                "AGORA_TOKEN_TTL_SECONDS must be between 1 and 86400."
            )
        return int(time.time()) + ttl
