from uuid import UUID

from django.db import IntegrityError, transaction
from django.db.models import (
    Case,
    F,
    Max,
    OuterRef,
    Prefetch,
    Q,
    QuerySet,
    Subquery,
    Value,
    When,
)
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from apps.communications.contact_blocks import blocked_call_peers, is_contact_blocked
from apps.communications.daos.interface.communications_dao_interface import (
    CommunicationsDAO,
)
from apps.communications.models import (
    CallEvent,
    CallMode,
    CallParticipant,
    CallSession,
    CallStatus,
    CallType,
    Conversation,
    ConversationParticipant,
    ConversationType,
    LiveStreamParticipant,
    LiveStreamParticipantRole,
    LiveStreamSession,
    LiveStreamStatus,
    LiveStreamVisibility,
    Message,
)
from apps.payments.referrals import settle_call_referrals
from apps.users.models import AccountStatus, User, UserPreferences


def _message_receipt(user: User, message_prefix: str = "") -> Case:
    sender = f"{message_prefix}sender"
    sent_at = f"{message_prefix}sent_at"
    message_id = f"{message_prefix}pk"

    def through(marker: str) -> Q:
        return Q(**{f"{sent_at}__lt": F(f"peer_{marker}_at")}) | Q(
            **{
                sent_at: F(f"peer_{marker}_at"),
                f"{message_id}__lte": F(f"peer_{marker}_id"),
            }
        )

    return Case(
        When(Q(**{sender: user}) & through("read"), then=Value("read")),
        When(Q(**{sender: user}) & through("delivered"), then=Value("delivered")),
        default=Value("sent"),
    )


def _peer_receipt_annotations(
    user: User, conversation_id: UUID | OuterRef
) -> dict[str, Subquery]:
    peer = ConversationParticipant.objects.filter(
        Q(conversation_id=conversation_id),
        is_active=True,
        conversation__conversation_type=ConversationType.ONE_TO_ONE.value,
    ).exclude(user=user)
    return {
        "peer_read_at": Subquery(peer.values("last_read_message__sent_at")[:1]),
        "peer_read_id": Subquery(peer.values("last_read_message_id")[:1]),
        "peer_delivered_at": Subquery(
            peer.values("last_delivered_message__sent_at")[:1]
        ),
        "peer_delivered_id": Subquery(peer.values("last_delivered_message_id")[:1]),
    }


class DjangoCommunicationsDAO(CommunicationsDAO):
    def create_conversation(
        self,
        user: User,
        participant_ids: list[UUID],
        conversation_type: str,
        title: str | None,
    ) -> Conversation:
        recipient_ids = set(participant_ids) - {user.pk}
        if (
            conversation_type == ConversationType.ONE_TO_ONE.value
            and len(recipient_ids) != 1
        ):
            raise ValidationError(
                {"participant_ids": "One-to-one chats require exactly one other user."}
            )
        if conversation_type == ConversationType.GROUP.value and not recipient_ids:
            raise ValidationError(
                {"participant_ids": "Group chats require at least one other user."}
            )

        recipients = list(
            User.objects.filter(
                pk__in=recipient_ids,
                account_status=AccountStatus.ACTIVE,
            )
        )
        if len(recipients) != len(recipient_ids):
            raise ValidationError(
                {"participant_ids": "One or more users do not exist or are inactive."}
            )

        with transaction.atomic():
            direct_key = None
            if conversation_type == ConversationType.ONE_TO_ONE.value:
                direct_key = ":".join(
                    sorted(
                        [str(user.pk), *(str(recipient.pk) for recipient in recipients)]
                    )
                )
                conversation, created = Conversation.objects.get_or_create(
                    direct_key=direct_key,
                    defaults={
                        "conversation_type": conversation_type,
                        "title": title,
                        "created_by": user,
                    },
                )
                if not created:
                    return conversation
            else:
                conversation = Conversation.objects.create(
                    conversation_type=conversation_type,
                    direct_key=direct_key,
                    title=title,
                    created_by=user,
                )
            ConversationParticipant.objects.bulk_create(
                [
                    ConversationParticipant(
                        conversation=conversation,
                        user=participant,
                        participant_role="admin"
                        if participant.pk == user.pk
                        else "member",
                    )
                    for participant in [user, *recipients]
                ]
            )
            return conversation

    def list_conversations(self, user: User) -> QuerySet[Conversation]:
        membership = ConversationParticipant.objects.filter(
            conversation_id=OuterRef("pk"), user=user, is_active=True
        )
        other_participants = (
            ConversationParticipant.objects.filter(
                Q(is_active=True)
                | Q(
                    conversation__conversation_type=ConversationType.ONE_TO_ONE.value,
                    user__account_status=AccountStatus.DELETED.value,
                )
            )
            .exclude(user=user)
            .select_related("user__profile")
            .order_by("joined_at", "pk")
        )
        return (
            Conversation.objects.filter(
                participants__user=user,
                participants__is_active=True,
            )
            .annotate(
                unread_count=Subquery(membership.values("unread_count")[:1]),
                is_pinned=Subquery(membership.values("is_pinned")[:1]),
                chat_deleted_at=Subquery(membership.values("chat_deleted_at")[:1]),
                chat_cleared_at=Subquery(membership.values("chat_cleared_at")[:1]),
            )
            .filter(
                Q(chat_deleted_at__isnull=True)
                | Q(last_message_at__gt=F("chat_deleted_at"))
            )
            .annotate(
                visible_last_message_at=Case(
                    When(last_message_at__lte=F("chat_cleared_at"), then=None),
                    default=F("last_message_at"),
                )
            )
            .annotate(**_peer_receipt_annotations(user, OuterRef("pk")))
            .annotate(last_receipt_status=_message_receipt(user, "last_message__"))
            .select_related("last_message__sender")
            .prefetch_related(
                Prefetch(
                    "participants",
                    queryset=other_participants,
                    to_attr="inbox_participants",
                )
            )
            .order_by(
                "-is_pinned",
                F("last_message_at").desc(nulls_last=True),
                "-created_at",
                "-pk",
            )
        )

    def list_chat_contacts(self, user: User) -> QuerySet[User]:
        conversation_ids = ConversationParticipant.objects.filter(
            user=user,
            is_active=True,
            conversation__messages__deleted_at__isnull=True,
            conversation__messages__isnull=False,
        ).values("conversation_id")
        contact_ids = (
            ConversationParticipant.objects.filter(
                conversation_id__in=conversation_ids,
                is_active=True,
            )
            .exclude(user=user)
            .values("user_id")
        )
        return (
            User.objects.filter(
                pk__in=contact_ids,
                account_status=AccountStatus.ACTIVE,
            )
            .distinct()
            .order_by("full_name", "user_name")
        )

    def clear_conversation_history(
        self, user: User, conversation_id: UUID, *, delete: bool
    ) -> None:
        with transaction.atomic():
            conversation = (
                Conversation.objects.select_for_update(of=("self",))
                .filter(
                    pk=conversation_id,
                    participants__user=user,
                    participants__is_active=True,
                )
                .first()
            )
            if conversation is None:
                raise NotFound("Conversation not found.")

            membership = ConversationParticipant.objects.get(
                conversation=conversation, user=user, is_active=True
            )
            cutoff = timezone.now()
            membership.chat_cleared_at = cutoff
            membership.unread_count = 0
            fields = ["chat_cleared_at", "unread_count"]
            if delete:
                membership.chat_deleted_at = cutoff
                membership.is_pinned = False
                fields += ["chat_deleted_at", "is_pinned"]
            membership.save(update_fields=fields)

    def list_messages(self, user: User, conversation_id: UUID) -> QuerySet[Message]:
        membership = ConversationParticipant.objects.filter(
            conversation_id=conversation_id, user=user, is_active=True
        ).first()
        if membership is None:
            raise NotFound("Conversation not found.")
        messages = Message.objects.filter(
            conversation_id=conversation_id, deleted_at__isnull=True
        )
        if membership.chat_cleared_at is not None:
            messages = messages.filter(sent_at__gt=membership.chat_cleared_at)
        if membership.chat_deleted_at is not None:
            messages = messages.filter(sent_at__gt=membership.chat_deleted_at)
        messages = messages.annotate(
            **_peer_receipt_annotations(user, conversation_id)
        ).annotate(receipt_status=_message_receipt(user))
        return messages.select_related("sender").order_by("-sent_at", "-pk")[:100]

    def mark_conversation_read(
        self,
        user: User,
        conversation_id: UUID,
        message_id: UUID,
        *,
        delivered_only: bool = False,
    ) -> None:
        with transaction.atomic():
            # Serialize reads with sends so newer messages stay unread.
            conversation = (
                Conversation.objects.select_for_update(of=("self",))
                .filter(
                    pk=conversation_id,
                    participants__user=user,
                    participants__is_active=True,
                )
                .first()
            )
            if conversation is None:
                raise NotFound("Conversation not found.")
            membership = ConversationParticipant.objects.select_related(
                "last_read_message", "last_delivered_message"
            ).get(conversation=conversation, user=user, is_active=True)
            message = Message.objects.filter(
                pk=message_id, conversation=conversation, deleted_at__isnull=True
            ).first()
            if message is None:
                raise NotFound("Message not found.")
            if any(
                cutoff is not None and message.sent_at <= cutoff
                for cutoff in (membership.chat_deleted_at, membership.chat_cleared_at)
            ):
                return
            if delivered_only:
                previous_delivery = membership.last_delivered_message
                if previous_delivery is None or (
                    previous_delivery.sent_at,
                    previous_delivery.pk,
                ) < (message.sent_at, message.pk):
                    membership.last_delivered_message = message
                    membership.save(update_fields=["last_delivered_message"])
                return

            previous = membership.last_read_message
            if previous is not None and (previous.sent_at, previous.pk) >= (
                message.sent_at,
                message.pk,
            ):
                return

            membership.last_read_message = message
            membership.unread_count = (
                Message.objects.filter(
                    conversation=conversation, deleted_at__isnull=True
                )
                .filter(
                    Q(sent_at__gt=message.sent_at)
                    | Q(sent_at=message.sent_at, pk__gt=message.pk)
                )
                .exclude(sender=user)
                .count()
            )
            membership.save(update_fields=["last_read_message", "unread_count"])

    def create_message(
        self,
        user: User,
        conversation_id: UUID,
        fields: dict[str, object],
    ) -> Message:
        with transaction.atomic():
            user = User.objects.select_for_update(no_key=True).get(pk=user.pk)
            if not user.is_active:
                raise PermissionDenied("This account is unavailable.")
            conversation = (
                Conversation.objects.select_for_update()
                .filter(
                    pk=conversation_id,
                    participants__user=user,
                    participants__is_active=True,
                )
                .first()
            )
            if conversation is None:
                raise NotFound("Conversation not found.")
            if conversation.conversation_type == ConversationType.ONE_TO_ONE.value:
                peer_id = (
                    ConversationParticipant.objects.filter(
                        conversation=conversation, is_active=True
                    )
                    .exclude(user=user)
                    .values_list("user_id", flat=True)
                    .first()
                )
                if peer_id is None:
                    raise PermissionDenied(
                        "Messages are unavailable for this conversation."
                    )
                if peer_id is not None and is_contact_blocked(
                    user.pk, peer_id, "messages"
                ):
                    raise PermissionDenied(
                        "Messages are unavailable for this conversation."
                    )
            if fields.get("client_message_id"):
                duplicate = Message.objects.filter(
                    sender=user,
                    client_message_id=fields["client_message_id"],
                ).first()
                if duplicate is not None:
                    return duplicate
            last_sequence = (
                Message.objects.filter(conversation=conversation)
                .aggregate(last=Max("seq"))
                .get("last")
                or 0
            )
            message = Message.objects.create(
                conversation=conversation,
                sender=user,
                seq=last_sequence + 1,
                **fields,
            )
            conversation.last_message = message
            conversation.last_message_at = message.sent_at
            conversation.save(
                update_fields=["last_message", "last_message_at", "updated_at"]
            )
            ConversationParticipant.objects.filter(
                conversation=conversation, is_active=True
            ).exclude(user=user).update(unread_count=F("unread_count") + 1)
            return message

    def create_call(
        self,
        user: User,
        call_type: str,
        receiver_id: UUID | None,
        conversation_id: UUID | None,
        idempotency_key: str | None = None,
    ) -> CallSession:
        if idempotency_key is not None:
            existing = CallSession.objects.filter(
                caller=user,
                idempotency_key=idempotency_key or "",
            ).first()
            if existing is not None:
                if existing.receiver is not None and is_contact_blocked(
                    user.pk, existing.receiver.pk, "calls"
                ):
                    raise PermissionDenied("This person is unavailable for calls.")
                return existing
        if (receiver_id is None) == (conversation_id is None):
            raise ValidationError("Provide either receiver_id or conversation_id.")
        conversation: Conversation | None = None
        receiver: User | None = None
        if conversation_id is not None:
            conversation = Conversation.objects.filter(
                pk=conversation_id,
                conversation_type=ConversationType.GROUP,
                participants__user=user,
                participants__is_active=True,
            ).first()
            if conversation is None:
                raise NotFound("Active group conversation not found.")
        if receiver_id is not None:
            receiver = User.objects.filter(
                pk=receiver_id,
                account_status=AccountStatus.ACTIVE,
            ).first()
            if receiver is None:
                raise NotFound("Active call recipient not found.")
            if receiver.pk == user.pk:
                raise ValidationError({"receiver_id": "You cannot call yourself."})
            if is_contact_blocked(user.pk, receiver.pk, "calls"):
                raise PermissionDenied("This person is unavailable for calls.")

        availability_field = (
            "video_calls_enabled"
            if call_type == CallType.VIDEO.value
            else "audio_calls_enabled"
        )
        unavailable_users = UserPreferences.objects.filter(
            **{availability_field: False},
        ).values("user_id")
        if receiver is not None and unavailable_users.filter(user=receiver).exists():
            raise ValidationError(
                {"receiver_id": "This person is unavailable for this call type."}
            )

        try:
            with transaction.atomic():
                call = CallSession.objects.create(
                    call_type=call_type,
                    call_mode=CallMode.GROUP
                    if conversation is not None
                    else CallMode.ONE_TO_ONE,
                    conversation=conversation,
                    caller=user,
                    receiver=receiver,
                    call_status=CallStatus.RINGING,
                    idempotency_key=idempotency_key or "",
                )
                participants = [user]
                if receiver is not None:
                    participants.append(receiver)
                elif conversation is not None:
                    participants.extend(
                        User.objects.filter(
                            conversation_participations__conversation=conversation,
                            conversation_participations__is_active=True,
                        ).exclude(
                            Q(pk=user.pk)
                            | Q(pk__in=unavailable_users)
                            | blocked_call_peers(user.pk)
                        )
                    )
                CallParticipant.objects.bulk_create(
                    [
                        CallParticipant(
                            call_session=call,
                            user=participant,
                            participant_role="caller"
                            if participant.pk == user.pk
                            else "participant",
                            participant_status="invited",
                        )
                        for participant in participants
                    ]
                )
                CallEvent.objects.create(
                    call_session=call,
                    user=user,
                    event_type="call_initiated",
                )
                return call
        except IntegrityError:
            if idempotency_key is None:
                raise
            existing = CallSession.objects.filter(
                caller=user,
                idempotency_key=idempotency_key,
            ).first()
            if existing is None:
                raise
            return existing

    def list_calls(
        self,
        user: User,
        category: str,
        call_type: str | None,
    ) -> QuerySet[CallSession]:
        calls = (
            CallSession.objects.filter(participants__user=user)
            .select_related("caller__profile", "receiver__profile", "conversation")
            .distinct()
        )
        if category == "missed":
            calls = calls.filter(call_status=CallStatus.MISSED)
        elif category == "incoming":
            calls = calls.filter(
                receiver=user,
                call_mode=CallMode.ONE_TO_ONE,
                call_status=CallStatus.RINGING,
            ).exclude(
                caller_id__in=User.objects.filter(blocked_call_peers(user.pk)).values(
                    "pk"
                )
            )
        elif category == "successful":
            calls = calls.filter(answered_at__isnull=False)
        if call_type in CallType.values:
            calls = calls.filter(call_type=call_type)
        return calls.order_by("-created_at")

    def mark_call_missed(self, user: User, call_id: UUID) -> CallSession:
        with transaction.atomic():
            call = (
                CallSession.objects.select_for_update()
                .filter(
                    pk=call_id,
                    receiver=user,
                    call_mode=CallMode.ONE_TO_ONE,
                )
                .first()
            )
            if call is None:
                raise NotFound("Incoming call not found.")
            if call.call_status != CallStatus.RINGING:
                raise ValidationError("Only unanswered ringing calls can be missed.")
            now = timezone.now()
            call.call_status = CallStatus.MISSED
            call.ended_at = now
            call.end_reason = "no_answer"
            call.save(update_fields=["call_status", "ended_at", "end_reason"])
            CallParticipant.objects.filter(
                call_session=call,
                user=user,
            ).update(left_at=now, participant_status="missed")
            CallEvent.objects.create(
                call_session=call,
                user=user,
                event_type="call_missed",
            )
            return call

    def reject_call(self, user: User, call_id: UUID) -> CallSession:
        with transaction.atomic():
            call = (
                CallSession.objects.select_for_update()
                .filter(
                    pk=call_id,
                    receiver=user,
                    call_mode=CallMode.ONE_TO_ONE,
                )
                .first()
            )
            if call is None:
                raise NotFound("Incoming call not found.")
            if call.call_status != CallStatus.RINGING:
                raise ValidationError("Only ringing calls can be rejected.")
            now = timezone.now()
            call.call_status = CallStatus.REJECTED
            call.ended_at = now
            call.end_reason = "recipient_rejected"
            call.save(update_fields=["call_status", "ended_at", "end_reason"])
            CallParticipant.objects.filter(
                call_session=call,
                user=user,
            ).update(left_at=now, participant_status="rejected")
            CallEvent.objects.create(
                call_session=call,
                user=user,
                event_type="call_rejected",
            )
            return call

    def get_call_for_user(self, user: User, call_id: UUID) -> CallSession:
        call = (
            CallSession.objects.filter(pk=call_id, participants__user=user)
            .distinct()
            .first()
        )
        if call is None:
            raise NotFound("Call not found.")
        return call

    def join_call(self, user: User, call: CallSession) -> None:
        with transaction.atomic():
            call = CallSession.objects.select_for_update().get(pk=call.pk)
            if call.call_status not in (CallStatus.RINGING, CallStatus.ACCEPTED):
                raise ValidationError("This call is no longer joinable.")
            participant = CallParticipant.objects.filter(
                call_session=call, user=user
            ).first()
            if participant is None:
                raise PermissionDenied("You are not invited to this call.")
            if call.receiver is not None and is_contact_blocked(
                call.caller.pk, call.receiver.pk, "calls"
            ):
                raise PermissionDenied("This call is unavailable.")
            if (
                call.receiver is None
                and user.pk != call.caller.pk
                and is_contact_blocked(call.caller.pk, user.pk, "calls")
            ):
                raise PermissionDenied("This call is unavailable.")
            now = timezone.now()
            participant.joined_at = participant.joined_at or now
            participant.left_at = None
            participant.participant_status = "joined"
            participant.save(
                update_fields=["joined_at", "left_at", "participant_status"]
            )
            is_answering = call.receiver == user or (
                call.call_mode == CallMode.GROUP and call.caller != user
            )
            update_fields = []
            if is_answering:
                call.call_status = CallStatus.ACCEPTED
                call.answered_at = call.answered_at or now
                call.started_at = call.started_at or now
                update_fields = ["call_status", "answered_at", "started_at"]
            if update_fields:
                call.save(update_fields=update_fields)
            CallEvent.objects.create(call_session=call, user=user, event_type="joined")

    def end_call(self, user: User, call: CallSession) -> CallSession:
        with transaction.atomic():
            call = CallSession.objects.select_for_update().get(pk=call.pk)
            if call.call_status in (
                CallStatus.ENDED,
                CallStatus.CANCELLED,
                CallStatus.REJECTED,
                CallStatus.MISSED,
                CallStatus.FAILED,
            ):
                return call
            is_group_initiator = (
                call.call_mode == CallMode.GROUP and call.caller.pk == user.pk
            )
            if call.call_mode == CallMode.GROUP and not is_group_initiator:
                raise PermissionDenied(
                    "Only the call initiator can end this group call."
                )
            is_active_participant = CallParticipant.objects.filter(
                call_session=call,
                user=user,
                participant_status="joined",
                left_at__isnull=True,
            ).exists()
            is_caller_cancelling = (
                call.caller.pk == user.pk and call.call_status == CallStatus.RINGING
            )
            if (
                not is_active_participant
                and not is_group_initiator
                and not is_caller_cancelling
            ):
                raise PermissionDenied(
                    "You are not an active participant in this call."
                )
            now = timezone.now()
            call.call_status = (
                CallStatus.CANCELLED if call.answered_at is None else CallStatus.ENDED
            )
            call.ended_at = now
            if call.started_at is not None:
                call.duration_seconds = max(
                    0, int((now - call.started_at).total_seconds())
                )
            call.end_reason = (
                "initiator_ended" if is_group_initiator else "participant_ended"
            )
            call.save(
                update_fields=[
                    "call_status",
                    "ended_at",
                    "duration_seconds",
                    "end_reason",
                ]
            )
            CallParticipant.objects.filter(
                call_session=call, left_at__isnull=True
            ).update(left_at=now, participant_status="left")
            CallEvent.objects.create(call_session=call, user=user, event_type="left")
            CallEvent.objects.create(
                call_session=call, user=user, event_type="session_ended"
            )
            settle_call_referrals(call)
            return call

    def leave_call(self, user: User, call: CallSession) -> CallSession:
        with transaction.atomic():
            call = CallSession.objects.select_for_update().get(pk=call.pk)
            if call.call_status in (CallStatus.ENDED, CallStatus.CANCELLED):
                return call
            participant = CallParticipant.objects.filter(
                call_session=call,
                user=user,
                participant_status="joined",
                left_at__isnull=True,
            ).first()
            if participant is None:
                raise PermissionDenied(
                    "You are not an active participant in this call."
                )
            now = timezone.now()
            participant.left_at = now
            participant.participant_status = "left"
            participant.save(update_fields=["left_at", "participant_status"])
            CallEvent.objects.create(
                call_session=call,
                user=user,
                event_type="left",
            )
            has_active_participants = CallParticipant.objects.filter(
                call_session=call,
                participant_status="joined",
                left_at__isnull=True,
            ).exists()
            if call.call_mode == CallMode.GROUP and has_active_participants:
                return call
            call.call_status = (
                CallStatus.CANCELLED if call.answered_at is None else CallStatus.ENDED
            )
            call.ended_at = now
            if call.started_at is not None:
                call.duration_seconds = max(
                    0, int((now - call.started_at).total_seconds())
                )
            call.end_reason = "participant_left"
            call.save(
                update_fields=[
                    "call_status",
                    "ended_at",
                    "duration_seconds",
                    "end_reason",
                ]
            )
            CallParticipant.objects.filter(
                call_session=call, left_at__isnull=True
            ).update(left_at=now, participant_status="left")
            CallEvent.objects.create(
                call_session=call,
                user=user,
                event_type="session_ended",
            )
            settle_call_referrals(call)
            return call

    def create_live_stream(
        self,
        user: User,
        fields: dict[str, object],
        idempotency_key: str | None = None,
    ) -> LiveStreamSession:
        if idempotency_key is not None:
            existing = LiveStreamSession.objects.filter(
                host_user=user,
                idempotency_key=idempotency_key,
            ).first()
            if existing is not None:
                return existing
        try:
            with transaction.atomic():
                stream = LiveStreamSession.objects.create(
                    host_user=user,
                    stream_status=LiveStreamStatus.SCHEDULED,
                    idempotency_key=idempotency_key or "",
                    **fields,
                )
                LiveStreamParticipant.objects.create(
                    live_stream_session=stream,
                    user=user,
                    participant_role=LiveStreamParticipantRole.HOST,
                    participant_status="invited",
                )
                return stream
        except IntegrityError:
            if idempotency_key is None:
                raise
            existing = LiveStreamSession.objects.filter(
                host_user=user,
                idempotency_key=idempotency_key,
            ).first()
            if existing is None:
                raise
            return existing

    def start_live_stream(self, user: User, stream_id: UUID) -> LiveStreamSession:
        with transaction.atomic():
            stream = (
                LiveStreamSession.objects.select_for_update()
                .filter(pk=stream_id, host_user=user)
                .first()
            )
            if stream is None:
                raise NotFound("Live stream not found.")
            if stream.stream_status != LiveStreamStatus.SCHEDULED:
                raise ValidationError("Only scheduled streams can be started.")
            now = timezone.now()
            stream.stream_status = LiveStreamStatus.LIVE
            stream.started_at = now
            stream.save(update_fields=["stream_status", "started_at", "updated_at"])
            LiveStreamParticipant.objects.filter(
                live_stream_session=stream,
                user=user,
                participant_role=LiveStreamParticipantRole.HOST,
            ).update(participant_status="joined", joined_at=now, left_at=None)
            return stream

    def join_live_stream(self, user: User, stream_id: UUID) -> LiveStreamSession:
        with transaction.atomic():
            stream = (
                LiveStreamSession.objects.select_for_update()
                .filter(
                    pk=stream_id,
                    stream_status=LiveStreamStatus.LIVE,
                )
                .first()
            )
            if stream is None:
                raise NotFound("Live stream not found.")
            participant = LiveStreamParticipant.objects.filter(
                live_stream_session=stream, user=user
            ).first()
            is_host = stream.host_user.pk == user.pk
            is_cohost = (
                participant is not None
                and participant.participant_role == LiveStreamParticipantRole.CO_HOST
            )
            if (
                not is_host
                and not is_cohost
                and stream.visibility != LiveStreamVisibility.PUBLIC
            ):
                raise PermissionDenied("This stream is not publicly accessible.")
            if participant is None:
                participant = LiveStreamParticipant.objects.create(
                    live_stream_session=stream,
                    user=user,
                    participant_role=LiveStreamParticipantRole.AUDIENCE,
                    participant_status="joined",
                    left_at=None,
                )
                joined = True
            else:
                joined = participant.participant_status != "joined"
                participant.participant_status = "joined"
                participant.joined_at = timezone.now()
                participant.left_at = None
                participant.save(
                    update_fields=["participant_status", "joined_at", "left_at"]
                )
            if (
                joined
                and participant.participant_role == LiveStreamParticipantRole.AUDIENCE
            ):
                stream.viewer_count += 1
                stream.save(update_fields=["viewer_count", "updated_at"])
            return stream

    def add_live_stream_cohost(
        self, actor: User, stream_id: UUID, user_id: UUID
    ) -> LiveStreamParticipant:
        with transaction.atomic():
            stream = (
                LiveStreamSession.objects.select_for_update()
                .filter(pk=stream_id, host_user=actor)
                .first()
            )
            if stream is None:
                raise NotFound("Live stream not found.")
            if stream.stream_status not in (
                LiveStreamStatus.SCHEDULED,
                LiveStreamStatus.LIVE,
            ):
                raise ValidationError("Co-hosts can only be invited to active streams.")
            invited_user = User.objects.filter(
                pk=user_id,
                account_status=AccountStatus.ACTIVE,
            ).first()
            if invited_user is None:
                raise NotFound("Active user not found.")
            if invited_user.pk == actor.pk:
                raise ValidationError("The host is already assigned as the host.")
            participant = LiveStreamParticipant.objects.filter(
                live_stream_session=stream,
                user=invited_user,
            ).first()
            if (
                participant is not None
                and participant.participant_role == LiveStreamParticipantRole.AUDIENCE
                and participant.participant_status == "joined"
            ):
                stream.viewer_count = max(0, stream.viewer_count - 1)
                stream.save(update_fields=["viewer_count", "updated_at"])
            participant, _ = LiveStreamParticipant.objects.update_or_create(
                live_stream_session=stream,
                user=invited_user,
                defaults={
                    "participant_role": LiveStreamParticipantRole.CO_HOST,
                    "participant_status": "invited",
                    "left_at": None,
                },
            )
            return participant

    def leave_live_stream(self, user: User, stream_id: UUID) -> LiveStreamSession:
        with transaction.atomic():
            stream = (
                LiveStreamSession.objects.select_for_update()
                .filter(pk=stream_id)
                .first()
            )
            if stream is None:
                raise NotFound("Live stream not found.")
            participant = LiveStreamParticipant.objects.filter(
                live_stream_session=stream,
                user=user,
                participant_status="joined",
                left_at__isnull=True,
            ).first()
            if participant is None:
                raise PermissionDenied("You are not an active stream participant.")
            participant.participant_status = "left"
            participant.left_at = timezone.now()
            participant.save(update_fields=["participant_status", "left_at"])
            if participant.participant_role == LiveStreamParticipantRole.AUDIENCE:
                stream.viewer_count = LiveStreamParticipant.objects.filter(
                    live_stream_session=stream,
                    participant_role=LiveStreamParticipantRole.AUDIENCE,
                    participant_status="joined",
                    left_at__isnull=True,
                ).count()
                stream.save(update_fields=["viewer_count", "updated_at"])
            return stream

    def get_live_stream_for_host(
        self, user: User, stream_id: UUID
    ) -> LiveStreamSession:
        stream = LiveStreamSession.objects.filter(pk=stream_id, host_user=user).first()
        if stream is None:
            raise NotFound("Live stream not found.")
        return stream

    def end_live_stream(self, user: User, stream_id: UUID) -> LiveStreamSession:
        with transaction.atomic():
            stream = (
                LiveStreamSession.objects.select_for_update()
                .filter(pk=stream_id, host_user=user)
                .first()
            )
            if stream is None:
                raise NotFound("Live stream not found.")
            if stream.stream_status == LiveStreamStatus.ENDED:
                return stream
            stream.stream_status = LiveStreamStatus.ENDED
            stream.ended_at = timezone.now()
            stream.viewer_count = 0
            stream.save(
                update_fields=[
                    "stream_status",
                    "ended_at",
                    "viewer_count",
                    "updated_at",
                ]
            )
            LiveStreamParticipant.objects.filter(
                live_stream_session=stream,
                participant_status="joined",
            ).update(participant_status="left", left_at=stream.ended_at)
            return stream
