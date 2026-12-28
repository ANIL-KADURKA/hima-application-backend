from __future__ import annotations

import logging
from datetime import datetime, timedelta
from urllib.parse import quote

import httpx
from django.conf import settings
from django.utils import timezone

from apps.communications.services.errors import (
    DailyAuthenticationError,
    DailyProviderUnavailable,
    DailyRateLimitError,
    DailyRoomCreationError,
    DailyRoomNotFoundError,
    DailyTokenGenerationError,
)
from apps.communications.services.interface.provider_interface import ProviderRoom

logger = logging.getLogger("apps.api")


class DailyProvider:
    code = "daily"

    def create_room(
        self,
        *,
        app_id: str,
        secret: str,
        room_name: str,
        expires_at: datetime,
        max_participants: int,
    ) -> ProviderRoom:
        if not app_id or not secret:
            raise DailyAuthenticationError()
        if (
            settings.DAILY_ROOM_TTL_SECONDS <= 0
            or settings.DAILY_MEETING_TOKEN_TTL_SECONDS <= 0
            or max_participants < 2
        ):
            raise DailyProviderUnavailable("Daily room settings are invalid.")
        payload: dict[str, object] = {
            "name": room_name,
            "privacy": "private",
            "properties": {
                "exp": int(expires_at.timestamp()),
                "max_participants": max_participants,
                "start_audio_off": True,
                "start_video_off": True,
                "enable_chat": False,
                "enable_recording": [],
            },
        }
        try:
            response = self._request(
                "POST",
                "/rooms",
                api_key=secret,
                payload=payload,
            )
        except DailyProviderUnavailable as exc:
            if type(exc) is not DailyProviderUnavailable:
                raise
            raise DailyRoomCreationError() from exc
        name = response.get("name")
        url = response.get("url")
        if not isinstance(name, str) or not isinstance(url, str):
            raise DailyRoomCreationError()
        return ProviderRoom(external_room_id=name, room_url=url)

    def create_meeting_token(
        self,
        *,
        app_id: str,
        secret: str,
        room_name: str,
        account: str,
        display_name: str,
        role: str,
        media_type: str,
        can_publish: bool,
        expires_at: datetime,
    ) -> str:
        del app_id
        if not secret:
            raise DailyAuthenticationError()
        payload: dict[str, object] = {
            "properties": {
                "room_name": room_name,
                "exp": int(expires_at.timestamp()),
                "eject_at_token_exp": True,  # nosec B105
                "user_id": account[:36],
                "user_name": display_name,
                "is_owner": role == "host",
                "start_audio_off": True,
                "start_video_off": True,
                "enable_screenshare": role in {"host", "co_host"},
                "permissions": {
                    "hasPresence": True,
                    "canSend": (
                        (["audio", "video"] if media_type == "video" else ["audio"])
                        if can_publish
                        else []
                    ),
                    "canReceive": {"base": True},
                    "canAdmin": role == "host",
                },
            }
        }
        try:
            response = self._request(
                "POST",
                "/meeting-tokens",
                api_key=secret,
                payload=payload,
            )
        except DailyProviderUnavailable as exc:
            if type(exc) is not DailyProviderUnavailable:
                raise
            raise DailyTokenGenerationError() from exc
        token = response.get("token")
        if not isinstance(token, str) or not token:
            raise DailyTokenGenerationError()
        return token

    def delete_room(self, *, app_id: str, secret: str, room_name: str) -> None:
        del app_id
        try:
            self._request(
                "DELETE",
                f"/rooms/{quote(room_name, safe='')}",
                api_key=secret,
                payload=None,
                allow_empty=True,
            )
        except DailyRoomNotFoundError:
            return

    def create_rtc_token(
        self,
        *,
        app_id: str,
        secret: str,
        account: str,
        channel: str,
        can_publish: bool,
    ) -> str:
        now = timezone.now()
        return self.create_meeting_token(
            app_id=app_id,
            secret=secret,
            account=account,
            display_name=account,
            room_name=channel,
            role="participant",
            media_type="video",
            can_publish=can_publish,
            expires_at=now
            + timedelta(seconds=settings.DAILY_MEETING_TOKEN_TTL_SECONDS),
        )

    def create_chat_token(self, *, app_id: str, secret: str, account: str) -> str:
        del app_id, secret, account
        raise DailyProviderUnavailable("Daily does not provide KANYA chat tokens.")

    @staticmethod
    def _request(
        method: str,
        path: str,
        *,
        api_key: str,
        payload: dict[str, object] | None,
        allow_empty: bool = False,
    ) -> dict[str, object]:
        base_url = settings.DAILY_API_BASE_URL.rstrip("/")
        timeout = settings.DAILY_HTTP_TIMEOUT_SECONDS
        if timeout <= 0:
            raise DailyProviderUnavailable("Daily HTTP timeout must be positive.")
        try:
            with httpx.Client(timeout=timeout) as client:
                response = client.request(
                    method,
                    f"{base_url}{path}",
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                )
        except httpx.TimeoutException as exc:
            logger.warning(
                "Daily API request timed out method=%s path=%s", method, path
            )
            raise DailyProviderUnavailable() from exc
        except httpx.TransportError as exc:
            logger.warning(
                "Daily API transport failure method=%s path=%s", method, path
            )
            raise DailyProviderUnavailable() from exc

        if response.status_code == 429:
            raise DailyRateLimitError()
        if response.status_code in {401, 403}:
            raise DailyAuthenticationError()
        if response.status_code == 404 and path.startswith("/rooms/"):
            raise DailyRoomNotFoundError()
        if response.status_code == 404:
            raise DailyProviderUnavailable()
        if response.status_code >= 500:
            raise DailyProviderUnavailable()
        if response.status_code >= 400:
            logger.warning(
                "Daily API rejected request method=%s path=%s status=%s",
                method,
                path,
                response.status_code,
            )
            raise DailyProviderUnavailable()
        if allow_empty and response.status_code == 204:
            return {}
        if allow_empty and not response.content:
            return {}
        try:
            body = response.json()
        except ValueError as exc:
            raise DailyProviderUnavailable() from exc
        if isinstance(body, dict) and all(isinstance(key, str) for key in body):
            return body
        raise DailyProviderUnavailable()

    @staticmethod
    def room_expiration() -> datetime:
        return timezone.now() + timedelta(seconds=settings.DAILY_ROOM_TTL_SECONDS)

    @staticmethod
    def token_expiration() -> datetime:
        return timezone.now() + timedelta(
            seconds=settings.DAILY_MEETING_TOKEN_TTL_SECONDS
        )
