from typing import Protocol
from uuid import UUID

from django.db.models import QuerySet

from apps.communications.models import (
    CallSession,
    Conversation,
    LiveStreamParticipant,
    LiveStreamSession,
    Message,
)
from apps.users.models import User


class CommunicationsDAO(Protocol):
    def create_conversation(
        self,
        user: User,
        participant_ids: list[UUID],
        conversation_type: str,
        title: str | None,
    ) -> Conversation: ...

    def list_conversations(self, user: User) -> QuerySet[Conversation]: ...

    def list_chat_contacts(self, user: User) -> QuerySet[User]: ...

    def clear_conversation_history(
        self, user: User, conversation_id: UUID, *, delete: bool
    ) -> None: ...

    def list_messages(self, user: User, conversation_id: UUID) -> QuerySet[Message]: ...

    def mark_conversation_read(
        self,
        user: User,
        conversation_id: UUID,
        message_id: UUID,
        *,
        delivered_only: bool = False,
    ) -> None: ...

    def create_message(
        self,
        user: User,
        conversation_id: UUID,
        fields: dict[str, object],
    ) -> Message: ...

    def create_call(
        self,
        user: User,
        call_type: str,
        receiver_id: UUID | None,
        conversation_id: UUID | None,
        idempotency_key: str | None = None,
    ) -> CallSession: ...

    def list_calls(
        self,
        user: User,
        category: str,
        call_type: str | None,
    ) -> QuerySet[CallSession]: ...

    def mark_call_missed(self, user: User, call_id: UUID) -> CallSession: ...

    def reject_call(self, user: User, call_id: UUID) -> CallSession: ...

    def get_call_for_user(self, user: User, call_id: UUID) -> CallSession: ...

    def join_call(self, user: User, call: CallSession) -> None: ...

    def end_call(self, user: User, call: CallSession) -> CallSession: ...

    def leave_call(self, user: User, call: CallSession) -> CallSession: ...

    def create_live_stream(
        self,
        user: User,
        fields: dict[str, object],
        idempotency_key: str | None = None,
    ) -> LiveStreamSession: ...

    def join_live_stream(self, user: User, stream_id: UUID) -> LiveStreamSession: ...

    def start_live_stream(self, user: User, stream_id: UUID) -> LiveStreamSession: ...

    def add_live_stream_cohost(
        self, actor: User, stream_id: UUID, user_id: UUID
    ) -> LiveStreamParticipant: ...

    def leave_live_stream(self, user: User, stream_id: UUID) -> LiveStreamSession: ...

    def get_live_stream_for_host(
        self, user: User, stream_id: UUID
    ) -> LiveStreamSession: ...

    def end_live_stream(self, user: User, stream_id: UUID) -> LiveStreamSession: ...
