import uuid

from django.conf import settings
from django.db import models

from apps.core.models import TimestampedModel


class ConversationType(models.TextChoices):
    ONE_TO_ONE = "one_to_one", "One to one"
    GROUP = "group", "Group"


class Conversation(TimestampedModel):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    conversation_type = models.CharField(
        max_length=20, choices=ConversationType.choices
    )
    direct_key = models.CharField(max_length=80, unique=True, null=True, blank=True)  # noqa: DJ001
    title = models.CharField(max_length=255, null=True, blank=True)  # noqa: DJ001
    photo_url = models.TextField(null=True, blank=True)  # noqa: DJ001
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="created_conversations",
        null=True,
        blank=True,
    )
    last_message = models.ForeignKey(
        "communications.Message",
        on_delete=models.SET_NULL,
        related_name="+",
        null=True,
        blank=True,
    )
    last_message_at = models.DateTimeField(null=True, blank=True)

    class Meta(TimestampedModel.Meta):
        db_table = "conversations"
        indexes = [models.Index(fields=["last_message_at"])]

    def __str__(self) -> str:
        return f"{self.conversation_type}:{self.pk}"


class ConversationParticipant(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    conversation = models.ForeignKey(
        Conversation, on_delete=models.CASCADE, related_name="participants"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="conversation_participations",
    )
    participant_role = models.CharField(max_length=30, default="member")
    last_read_message = models.ForeignKey(
        "communications.Message",
        on_delete=models.SET_NULL,
        related_name="+",
        null=True,
        blank=True,
    )
    last_delivered_message = models.ForeignKey(
        "communications.Message",
        on_delete=models.SET_NULL,
        related_name="+",
        null=True,
        blank=True,
    )
    unread_count = models.PositiveIntegerField(default=0)
    chat_cleared_at = models.DateTimeField(null=True, blank=True)
    chat_deleted_at = models.DateTimeField(null=True, blank=True)
    is_muted = models.BooleanField(default=False)
    is_pinned = models.BooleanField(default=False)
    joined_at = models.DateTimeField(auto_now_add=True)
    left_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "conversation_participants"
        constraints = [
            models.UniqueConstraint(
                fields=["conversation", "user"], name="uq_conversation_participant"
            )
        ]
        indexes = [models.Index(fields=["user", "is_active"])]

    def __str__(self) -> str:
        return str(self.pk)


class Message(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    conversation = models.ForeignKey(
        Conversation, on_delete=models.CASCADE, related_name="messages"
    )
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="sent_messages",
    )
    seq = models.PositiveBigIntegerField(null=True, blank=True)
    client_message_id = models.CharField(max_length=64, null=True, blank=True)  # noqa: DJ001
    message_type = models.CharField(max_length=30, default="text")
    message_text = models.TextField(null=True, blank=True)  # noqa: DJ001
    metadata = models.JSONField(null=True, blank=True)  # noqa: DJ001
    reply_to = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        related_name="replies",
        null=True,
        blank=True,
    )
    sent_at = models.DateTimeField(auto_now_add=True)
    edited_at = models.DateTimeField(null=True, blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "messages"
        constraints = [
            models.UniqueConstraint(
                fields=["sender", "client_message_id"],
                name="uq_message_sender_client_id",
            )
        ]
        indexes = [models.Index(fields=["conversation", "seq"])]

    def __str__(self) -> str:
        return str(self.pk)


class MessageAttachment(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    message = models.ForeignKey(
        Message, on_delete=models.CASCADE, related_name="attachments"
    )
    media_type = models.CharField(max_length=30)
    media_url = models.TextField()
    thumbnail_url = models.TextField(null=True, blank=True)  # noqa: DJ001
    mime_type = models.CharField(max_length=100, null=True, blank=True)  # noqa: DJ001
    size_bytes = models.PositiveBigIntegerField(null=True, blank=True)
    duration_seconds = models.PositiveIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "message_attachments"

    def __str__(self) -> str:
        return str(self.pk)


class MessageDeliveryStatus(models.TextChoices):
    SENT = "sent", "Sent"
    DELIVERED = "delivered", "Delivered"
    READ = "read", "Read"


class MessageStatus(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    message = models.ForeignKey(
        Message, on_delete=models.CASCADE, related_name="delivery_statuses"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="message_statuses",
    )
    delivery_status = models.CharField(
        max_length=20,
        choices=MessageDeliveryStatus.choices,
        default=MessageDeliveryStatus.SENT,
    )
    delivered_at = models.DateTimeField(null=True, blank=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "message_status"
        constraints = [
            models.UniqueConstraint(
                fields=["message", "user"], name="uq_message_user_status"
            )
        ]

    def __str__(self) -> str:
        return str(self.pk)
