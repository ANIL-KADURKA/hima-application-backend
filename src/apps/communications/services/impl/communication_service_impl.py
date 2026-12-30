import logging
from uuid import UUID

from django.conf import settings
from django.db import DatabaseError, transaction
from django.db.models import QuerySet
from django.utils import timezone
from rest_framework.exceptions import APIException, NotFound, ValidationError

from apps.communications.daos.impl.django_communications_dao import (
    DjangoCommunicationsDAO,
)
from apps.communications.daos.interface.communications_dao_interface import (
    CommunicationsDAO,
)
from apps.communications.models import (
    CallEvent,
    CallSession,
    CallStatus,
    CommunicationCallProviderSession,
    CommunicationProvider,
    CommunicationProviderIdentity,
    Conversation,
    LiveStreamParticipant,
    LiveStreamProviderSession,
    LiveStreamSession,
    Message,
)
from apps.communications.services.impl.provider_service_impl import (
    CommunicationProviderService,
    ProviderToken,
)
from apps.users.models import User

logger = logging.getLogger("apps.api")


class CommunicationsService:
    def __init__(
        self,
        dao: CommunicationsDAO | None = None,
        provider_service: CommunicationProviderService | None = None,
    ) -> None:
        self._dao = dao or DjangoCommunicationsDAO()
        self._providers = provider_service or CommunicationProviderService()

    def create_conversation(
        self,
        user: User,
        participant_ids: list[UUID],
        conversation_type: str,
        title: str | None,
    ) -> Conversation:
        return self._dao.create_conversation(
            user, participant_ids, conversation_type, title
        )

    def list_conversations(self, user: User) -> QuerySet[Conversation]:
        return self._dao.list_conversations(user)

    def list_chat_contacts(self, user: User) -> QuerySet[User]:
        return self._dao.list_chat_contacts(user)

    def clear_conversation_history(
        self, user: User, conversation_id: UUID, *, delete: bool
    ) -> None:
        self._dao.clear_conversation_history(user, conversation_id, delete=delete)

    def list_messages(self, user: User, conversation_id: UUID) -> QuerySet[Message]:
        return self._dao.list_messages(user, conversation_id)

    def mark_conversation_read(
        self,
        user: User,
        conversation_id: UUID,
        message_id: UUID,
        *,
        delivered_only: bool = False,
    ) -> None:
        self._dao.mark_conversation_read(
            user, conversation_id, message_id, delivered_only=delivered_only
        )

    def create_message(
        self, user: User, conversation_id: UUID, fields: dict[str, object]
    ) -> Message:
        return self._dao.create_message(user, conversation_id, fields)

    def create_call(
        self,
        user: User,
        call_type: str,
        receiver_id: UUID | None,
        conversation_id: UUID | None,
        idempotency_key: str | None = None,
    ) -> tuple[CallSession, ProviderToken, str]:
        call = self._dao.create_call(
            user,
            call_type,
            receiver_id,
            conversation_id,
            idempotency_key,
        )
        token: ProviderToken | None = None
        provider_error: APIException | None = None
        room_created = False
        try:
            with transaction.atomic():
                call = CallSession.objects.select_for_update().get(pk=call.pk)
                existing_provider_session = (
                    CommunicationCallProviderSession.objects.select_related("provider")
                    .filter(call_session=call)
                    .first()
                )
                if existing_provider_session is not None:
                    if call.call_status not in (
                        CallStatus.RINGING,
                        CallStatus.ACCEPTED,
                    ):
                        raise ValidationError(
                            "This idempotent call request has already ended."
                        )
                    metadata = existing_provider_session.session_metadata or {}
                    room_url = metadata.get("room_url")
                    token = self._providers.create_token_for_room(
                        capability=call.call_type,
                        provider_code=existing_provider_session.provider.code,
                        room_name=(
                            existing_provider_session.external_channel_id
                            or str(call.pk)
                        ),
                        room_url=room_url if isinstance(room_url, str) else None,
                        account=str(user.pk),
                        display_name=user.full_name or user.get_username(),
                        role="participant",
                        media_type=call.call_type,
                        can_publish=True,
                    )
                    return call, token, str(call.pk)
                if call.call_status == CallStatus.FAILED:
                    raise ValidationError(
                        "The previous idempotent call attempt failed."
                    )
                try:
                    token = self._providers.create_room_and_token(
                        capability=call_type,
                        session_id=str(call.pk),
                        account=str(user.pk),
                        display_name=user.full_name or user.get_username(),
                        role="participant",
                        media_type=call_type,
                        can_publish=True,
                        max_participants=(
                            2
                            if call.receiver is not None
                            else settings.DAILY_MAX_ROOM_PARTICIPANTS
                        ),
                    )
                    room_created = True
                except APIException as exc:
                    call.call_status = CallStatus.FAILED
                    call.ended_at = timezone.now()
                    call.end_reason = "provider_error"
                    call.save(update_fields=["call_status", "ended_at", "end_reason"])
                    CallEvent.objects.create(
                        call_session=call,
                        user=user,
                        event_type="provider_failed",
                    )
                    provider_error = exc
                if token is not None:
                    provider = CommunicationProvider.objects.get(
                        code=token.provider_code
                    )
                    CommunicationCallProviderSession.objects.create(
                        call_session=call,
                        provider=provider,
                        external_channel_id=token.room_name,
                        external_session_id=token.room_name,
                        session_status="active",
                        session_metadata={
                            "room_url": token.room_url,
                            "environment": settings.KANYA_ENVIRONMENT,
                        },
                    )
        except DatabaseError:
            if room_created and token is not None and token.room_name:
                self._cleanup_provider_room(
                    call.call_type, token.provider_code, token.room_name
                )
            raise
        if provider_error is not None:
            raise provider_error
        if token is None:
            raise RuntimeError("Call provider initialization returned no token.")
        return call, token, str(call.pk)

    def list_calls(
        self,
        user: User,
        category: str,
        call_type: str | None,
    ) -> QuerySet[CallSession]:
        return self._dao.list_calls(user, category, call_type)

    def mark_call_missed(self, user: User, call_id: UUID) -> CallSession:
        call = self._dao.mark_call_missed(user, call_id)
        self._close_call_room_if_ended(call)
        return call

    def reject_call(self, user: User, call_id: UUID) -> CallSession:
        call = self._dao.reject_call(user, call_id)
        self._close_call_room_if_ended(call)
        return call

    def join_call(
        self, user: User, call_id: UUID
    ) -> tuple[CallSession, ProviderToken, str]:
        call = self._dao.get_call_for_user(user, call_id)
        self._dao.join_call(user, call)
        provider_session = (
            CommunicationCallProviderSession.objects.select_related("provider")
            .filter(call_session=call)
            .first()
        )
        if provider_session is None or not provider_session.external_channel_id:
            raise NotFound("Call provider session not found.")
        metadata = provider_session.session_metadata or {}
        room_url = metadata.get("room_url")
        token = self._providers.create_token_for_room(
            capability=call.call_type,
            provider_code=provider_session.provider.code,
            room_name=provider_session.external_channel_id,
            room_url=room_url if isinstance(room_url, str) else None,
            account=str(user.pk),
            display_name=user.full_name or user.get_username(),
            role="participant",
            media_type=call.call_type,
            can_publish=True,
        )
        call.refresh_from_db()
        return call, token, str(call.pk)

    def leave_call(self, user: User, call_id: UUID) -> CallSession:
        call = self._dao.get_call_for_user(user, call_id)
        call = self._dao.leave_call(user, call)
        self._close_call_room_if_ended(call)
        return call

    def end_call(self, user: User, call_id: UUID) -> CallSession:
        call = self._dao.get_call_for_user(user, call_id)
        ended_call = self._dao.end_call(user, call)
        self._close_call_room_if_ended(ended_call)
        return ended_call

    def get_call_details(
        self, user: User, call_id: UUID
    ) -> tuple[CallSession, str | None, str | None]:
        call = self._dao.get_call_for_user(user, call_id)
        provider_session = (
            CommunicationCallProviderSession.objects.select_related("provider")
            .filter(call_session=call)
            .first()
        )
        if provider_session is None:
            return call, None, None
        room_url = (provider_session.session_metadata or {}).get("room_url")
        return (
            call,
            provider_session.provider.code,
            room_url if isinstance(room_url, str) else None,
        )

    def _close_call_room_if_ended(self, call: CallSession) -> None:
        if call.call_status not in (
            CallStatus.ENDED,
            CallStatus.CANCELLED,
            CallStatus.MISSED,
            CallStatus.REJECTED,
            CallStatus.FAILED,
        ):
            return
        provider_session = (
            CommunicationCallProviderSession.objects.select_related("provider")
            .filter(call_session=call, ended_at__isnull=True)
            .first()
        )
        if provider_session is None:
            return
        room_name = provider_session.external_channel_id
        if room_name:
            self._providers.delete_room(
                capability=call.call_type,
                provider_code=provider_session.provider.code,
                room_name=room_name,
            )
        provider_session.ended_at = call.ended_at or timezone.now()
        provider_session.session_status = "ended"
        provider_session.save(update_fields=["ended_at", "session_status"])

    def create_live_stream(
        self,
        user: User,
        fields: dict[str, object],
        idempotency_key: str | None = None,
    ) -> tuple[LiveStreamSession, ProviderToken, str]:
        stream = self._dao.create_live_stream(user, fields, idempotency_key)
        token: ProviderToken | None = None
        provider_error: APIException | None = None
        room_created = False
        try:
            with transaction.atomic():
                stream = LiveStreamSession.objects.select_for_update().get(pk=stream.pk)
                existing_provider_session = (
                    LiveStreamProviderSession.objects.select_related("provider")
                    .filter(live_stream_session=stream)
                    .first()
                )
                if existing_provider_session is not None:
                    if stream.stream_status not in {"scheduled", "live"}:
                        raise ValidationError(
                            "This idempotent stream request has already ended."
                        )
                    metadata = existing_provider_session.session_metadata or {}
                    room_url = metadata.get("room_url")
                    token = self._providers.create_token_for_room(
                        capability="live_stream",
                        provider_code=existing_provider_session.provider.code,
                        room_name=(
                            existing_provider_session.external_channel_id
                            or str(stream.pk)
                        ),
                        room_url=room_url if isinstance(room_url, str) else None,
                        account=str(user.pk),
                        display_name=user.full_name or user.get_username(),
                        role="host",
                        media_type="video",
                        can_publish=True,
                    )
                    return stream, token, str(stream.pk)
                if stream.stream_status == "cancelled":
                    raise ValidationError(
                        "The previous idempotent stream attempt failed."
                    )
                try:
                    token = self._providers.create_room_and_token(
                        capability="live_stream",
                        session_id=str(stream.pk),
                        account=str(user.pk),
                        display_name=user.full_name or user.get_username(),
                        role="host",
                        media_type="video",
                        can_publish=True,
                        max_participants=settings.DAILY_MAX_ROOM_PARTICIPANTS,
                    )
                    room_created = True
                except APIException as exc:
                    stream.stream_status = "cancelled"
                    stream.ended_at = timezone.now()
                    stream.save(
                        update_fields=["stream_status", "ended_at", "updated_at"]
                    )
                    provider_error = exc
                if token is not None:
                    provider = CommunicationProvider.objects.get(
                        code=token.provider_code
                    )
                    LiveStreamProviderSession.objects.create(
                        live_stream_session=stream,
                        provider=provider,
                        external_channel_id=token.room_name,
                        external_session_id=token.room_name,
                        session_metadata={
                            "room_url": token.room_url,
                            "environment": settings.KANYA_ENVIRONMENT,
                        },
                    )
        except DatabaseError:
            if room_created and token is not None and token.room_name:
                self._cleanup_provider_room(
                    "live_stream", token.provider_code, token.room_name
                )
            raise
        if provider_error is not None:
            raise provider_error
        if token is None:
            raise RuntimeError("Live-stream provider initialization returned no token.")
        return stream, token, str(stream.pk)

    def _cleanup_provider_room(
        self, capability: str, provider_code: str, room_name: str
    ) -> None:
        try:
            self._providers.delete_room(
                capability=capability,
                provider_code=provider_code,
                room_name=room_name,
            )
        except APIException:
            logger.exception(
                "Provider room cleanup failed provider=%s room=%s",
                provider_code,
                room_name,
            )

    def start_live_stream(
        self, user: User, stream_id: UUID
    ) -> tuple[LiveStreamSession, ProviderToken, str]:
        stream = self._dao.get_live_stream_for_host(user, stream_id)
        if stream.stream_status != "scheduled":
            raise ValidationError("Only scheduled streams can be started.")
        provider_session = self._live_stream_provider_session(stream)
        room_url = (provider_session.session_metadata or {}).get("room_url")
        token = self._providers.create_token_for_room(
            capability="live_stream",
            provider_code=provider_session.provider.code,
            room_name=provider_session.external_channel_id or "",
            room_url=room_url if isinstance(room_url, str) else None,
            account=str(user.pk),
            display_name=user.full_name or user.get_username(),
            role="host",
            media_type="video",
            can_publish=True,
        )
        stream = self._dao.start_live_stream(user, stream_id)
        return stream, token, provider_session.external_channel_id or str(stream.pk)

    def join_live_stream(
        self, user: User, stream_id: UUID
    ) -> tuple[LiveStreamSession, ProviderToken, str]:
        stream = self._dao.join_live_stream(user, stream_id)
        participant = LiveStreamParticipant.objects.get(
            live_stream_session=stream,
            user=user,
        )
        provider_session = self._live_stream_provider_session(stream)
        metadata = provider_session.session_metadata or {}
        role = participant.participant_role
        can_publish = role in {"host", "co_host"}
        token = self._providers.create_token_for_room(
            capability="live_stream",
            provider_code=provider_session.provider.code,
            room_name=provider_session.external_channel_id or "",
            room_url=(
                metadata.get("room_url")
                if isinstance(metadata.get("room_url"), str)
                else None
            ),
            account=str(user.pk),
            display_name=user.full_name or user.get_username(),
            role=role,
            media_type="video",
            can_publish=can_publish,
        )
        return stream, token, provider_session.external_channel_id or str(stream.pk)

    def add_live_stream_cohost(
        self, user: User, stream_id: UUID, user_id: UUID
    ) -> tuple[LiveStreamParticipant, ProviderToken]:
        participant = self._dao.add_live_stream_cohost(user, stream_id, user_id)
        stream = participant.live_stream_session
        provider_session = self._live_stream_provider_session(stream)
        metadata = provider_session.session_metadata or {}
        token = self._providers.create_token_for_room(
            capability="live_stream",
            provider_code=provider_session.provider.code,
            room_name=provider_session.external_channel_id or "",
            room_url=(
                metadata.get("room_url")
                if isinstance(metadata.get("room_url"), str)
                else None
            ),
            account=str(participant.user.pk),
            display_name=participant.user.full_name or participant.user.get_username(),
            role="co_host",
            media_type="video",
            can_publish=True,
        )
        return participant, token

    def leave_live_stream(self, user: User, stream_id: UUID) -> LiveStreamSession:
        return self._dao.leave_live_stream(user, stream_id)

    def create_chat_token(self, user: User) -> ProviderToken:
        token = self._providers.create_chat_token(account=str(user.pk))
        provider = CommunicationProvider.objects.get(code=token.provider_code)
        CommunicationProviderIdentity.objects.get_or_create(
            user=user,
            provider=provider,
            defaults={"external_user_id": str(user.pk)},
        )
        return token

    def end_live_stream(self, user: User, stream_id: UUID) -> LiveStreamSession:
        stream = self._dao.get_live_stream_for_host(user, stream_id)
        provider_session = self._live_stream_provider_session(stream)
        ended_stream = self._dao.end_live_stream(user, stream_id)
        if provider_session.external_channel_id:
            self._providers.delete_room(
                capability="live_stream",
                provider_code=provider_session.provider.code,
                room_name=provider_session.external_channel_id,
            )
        metadata = provider_session.session_metadata or {}
        metadata["ended_at"] = (
            ended_stream.ended_at.isoformat()
            if ended_stream.ended_at is not None
            else timezone.now().isoformat()
        )
        provider_session.session_metadata = metadata
        provider_session.save(update_fields=["session_metadata", "updated_at"])
        return ended_stream

    @staticmethod
    def _live_stream_provider_session(
        stream: LiveStreamSession,
    ) -> LiveStreamProviderSession:
        provider_session = (
            LiveStreamProviderSession.objects.select_related("provider")
            .filter(live_stream_session=stream)
            .first()
        )
        if provider_session is None or not provider_session.external_channel_id:
            raise NotFound("Live stream provider session not found.")
        return provider_session
