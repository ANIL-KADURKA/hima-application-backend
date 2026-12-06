from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True)
class ProviderRoom:
    external_room_id: str
    room_url: str | None


class CommunicationProvider(Protocol):
    code: str

    def create_room(
        self,
        *,
        app_id: str,
        secret: str,
        room_name: str,
        expires_at: datetime,
        max_participants: int,
    ) -> ProviderRoom: ...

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
    ) -> str: ...

    def delete_room(self, *, app_id: str, secret: str, room_name: str) -> None: ...

    def create_rtc_token(
        self,
        *,
        app_id: str,
        secret: str,
        account: str,
        channel: str,
        can_publish: bool,
    ) -> str: ...

    def create_chat_token(self, *, app_id: str, secret: str, account: str) -> str: ...
