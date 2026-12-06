import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.communications.models.conversation_model import Conversation


class CallType(models.TextChoices):
    AUDIO = "audio", "Audio"
    VIDEO = "video", "Video"


class CallMode(models.TextChoices):
    ONE_TO_ONE = "one_to_one", "One to one"
    GROUP = "group", "Group"


class CallStatus(models.TextChoices):
    INITIATED = "initiated", "Initiated"
    RINGING = "ringing", "Ringing"
    ACCEPTED = "accepted", "Accepted"
    REJECTED = "rejected", "Rejected"
    CANCELLED = "cancelled", "Cancelled"
    MISSED = "missed", "Missed"
    ENDED = "ended", "Ended"
    FAILED = "failed", "Failed"


class CallSession(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    call_type = models.CharField(max_length=10, choices=CallType.choices)
    call_mode = models.CharField(
        max_length=20, choices=CallMode.choices, default=CallMode.ONE_TO_ONE
    )
    call_status = models.CharField(
        max_length=20, choices=CallStatus.choices, default=CallStatus.RINGING
    )
    conversation = models.ForeignKey(
        Conversation,
        on_delete=models.SET_NULL,
        related_name="calls",
        null=True,
        blank=True,
    )
    caller = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="outgoing_calls",
    )
    receiver = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="incoming_calls",
        null=True,
        blank=True,
    )
    started_at = models.DateTimeField(null=True, blank=True)
    answered_at = models.DateTimeField(null=True, blank=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    duration_seconds = models.PositiveIntegerField(default=0)
    end_reason = models.CharField(max_length=50, null=True, blank=True)  # noqa: DJ001
    idempotency_key = models.CharField(max_length=128, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "call_sessions"
        indexes = [
            models.Index(fields=["caller", "created_at"]),
            models.Index(fields=["receiver", "created_at"]),
            models.Index(fields=["call_status"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["caller", "idempotency_key"],
                condition=~Q(idempotency_key=""),
                name="uq_call_caller_idempotency",
            )
        ]

    def __str__(self) -> str:
        return f"{self.call_type}:{self.pk}"


class CallParticipant(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    call_session = models.ForeignKey(
        CallSession, on_delete=models.CASCADE, related_name="participants"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="call_participations",
    )
    participant_role = models.CharField(max_length=30, default="participant")
    joined_at = models.DateTimeField(null=True, blank=True)
    left_at = models.DateTimeField(null=True, blank=True)
    participant_status = models.CharField(max_length=30, default="invited")

    class Meta:
        db_table = "call_participants"
        constraints = [
            models.UniqueConstraint(
                fields=["call_session", "user"], name="uq_call_session_participant"
            )
        ]

    def __str__(self) -> str:
        return str(self.pk)


class CallEvent(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    call_session = models.ForeignKey(
        CallSession, on_delete=models.CASCADE, related_name="events"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="call_events",
        null=True,
        blank=True,
    )
    event_type = models.CharField(max_length=50)
    event_data = models.JSONField(null=True, blank=True)  # noqa: DJ001
    occurred_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "call_events"
        indexes = [models.Index(fields=["call_session", "occurred_at"])]

    def __str__(self) -> str:
        return f"{self.event_type}:{self.pk}"
