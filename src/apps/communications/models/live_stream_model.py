import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.communications.models.conversation_model import Conversation
from apps.core.models import TimestampedModel


class LiveStreamStatus(models.TextChoices):
    SCHEDULED = "scheduled", "Scheduled"
    LIVE = "live", "Live"
    PAUSED = "paused", "Paused"
    ENDED = "ended", "Ended"
    CANCELLED = "cancelled", "Cancelled"


class LiveStreamVisibility(models.TextChoices):
    PUBLIC = "public", "Public"
    FOLLOWERS = "followers", "Followers"
    PRIVATE = "private", "Private"


class LiveStreamParticipantRole(models.TextChoices):
    HOST = "host", "Host"
    CO_HOST = "co_host", "Co-host"
    AUDIENCE = "audience", "Audience"


class LiveStreamSession(TimestampedModel):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    host_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="hosted_live_streams",
    )
    conversation = models.ForeignKey(
        Conversation,
        on_delete=models.SET_NULL,
        related_name="live_streams",
        null=True,
        blank=True,
    )
    title = models.CharField(max_length=255, null=True, blank=True)  # noqa: DJ001
    description = models.TextField(null=True, blank=True)  # noqa: DJ001
    cover_image_url = models.TextField(null=True, blank=True)  # noqa: DJ001
    stream_status = models.CharField(
        max_length=20,
        choices=LiveStreamStatus.choices,
        default=LiveStreamStatus.SCHEDULED,
    )
    visibility = models.CharField(
        max_length=20,
        choices=LiveStreamVisibility.choices,
        default=LiveStreamVisibility.PUBLIC,
    )
    scheduled_at = models.DateTimeField(null=True, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    viewer_count = models.PositiveIntegerField(default=0)
    idempotency_key = models.CharField(max_length=128, blank=True, default="")

    class Meta(TimestampedModel.Meta):
        db_table = "live_stream_sessions"
        indexes = [
            models.Index(fields=["host_user", "created_at"]),
            models.Index(fields=["stream_status", "scheduled_at"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["host_user", "idempotency_key"],
                condition=~Q(idempotency_key=""),
                name="uq_live_stream_host_idempotency",
            )
        ]

    def __str__(self) -> str:
        return f"{self.title or 'Live stream'}:{self.pk}"


class LiveStreamParticipant(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    live_stream_session = models.ForeignKey(
        LiveStreamSession, on_delete=models.CASCADE, related_name="participants"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="live_stream_participations",
    )
    participant_role = models.CharField(
        max_length=20,
        choices=LiveStreamParticipantRole.choices,
        default=LiveStreamParticipantRole.AUDIENCE,
    )
    participant_status = models.CharField(max_length=20, default="joined")
    joined_at = models.DateTimeField(auto_now_add=True)
    left_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "live_stream_participants"
        constraints = [
            models.UniqueConstraint(
                fields=["live_stream_session", "user"],
                name="uq_live_stream_participant",
            )
        ]
        indexes = [models.Index(fields=["user", "joined_at"])]

    def __str__(self) -> str:
        return str(self.pk)
