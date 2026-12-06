import uuid

from django.db import models

from apps.core.models import TimestampedModel


class CommunicationCapability(models.TextChoices):
    CHAT = "chat", "Chat"
    AUDIO = "audio", "Audio"
    VIDEO = "video", "Video"
    LIVE_STREAM = "live_stream", "Live stream"


class CommunicationProvider(TimestampedModel):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    code = models.CharField(max_length=50, unique=True)
    name = models.CharField(max_length=100)
    is_active = models.BooleanField(default=True)

    class Meta(TimestampedModel.Meta):
        db_table = "communication_providers"

    def __str__(self) -> str:
        return self.code


class CommunicationProviderCapability(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    provider = models.ForeignKey(
        CommunicationProvider,
        on_delete=models.CASCADE,
        related_name="capabilities",
    )
    capability = models.CharField(
        max_length=30, choices=CommunicationCapability.choices
    )
    is_supported = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "communication_provider_capabilities"
        constraints = [
            models.UniqueConstraint(
                fields=["provider", "capability"],
                name="uq_provider_capability",
            )
        ]

    def __str__(self) -> str:
        return f"{self.provider.code}:{self.capability}"


class CommunicationProviderConfig(TimestampedModel):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    provider = models.ForeignKey(
        CommunicationProvider,
        on_delete=models.CASCADE,
        related_name="configs",
    )
    environment = models.CharField(max_length=30)
    app_identifier = models.CharField(  # noqa: DJ001
        max_length=255, null=True, blank=True
    )
    secret_reference = models.CharField(  # noqa: DJ001
        max_length=255, null=True, blank=True
    )
    config_data = models.JSONField(null=True, blank=True)  # noqa: DJ001
    is_active = models.BooleanField(default=True)

    class Meta(TimestampedModel.Meta):
        db_table = "communication_provider_configs"
        constraints = [
            models.UniqueConstraint(
                fields=["provider", "environment"], name="uq_provider_config_env"
            )
        ]

    def __str__(self) -> str:
        return f"{self.provider.code}:{self.environment}"


class CommunicationProviderIdentity(TimestampedModel):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        "users.User",
        on_delete=models.CASCADE,
        related_name="communication_provider_identities",
    )
    provider = models.ForeignKey(
        CommunicationProvider,
        on_delete=models.CASCADE,
        related_name="user_identities",
    )
    external_user_id = models.CharField(max_length=255)

    class Meta(TimestampedModel.Meta):
        db_table = "communication_provider_identities"
        constraints = [
            models.UniqueConstraint(
                fields=["provider", "external_user_id"],
                name="uq_provider_external_user",
            ),
            models.UniqueConstraint(
                fields=["user", "provider"], name="uq_user_provider_identity"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.provider.code}:{self.external_user_id}"


class CommunicationConversationProvider(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    conversation = models.ForeignKey(
        "communications.Conversation",
        on_delete=models.CASCADE,
        related_name="provider_refs",
    )
    provider = models.ForeignKey(
        CommunicationProvider,
        on_delete=models.CASCADE,
        related_name="conversation_refs",
    )
    external_conversation_id = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "communication_conversation_providers"
        constraints = [
            models.UniqueConstraint(
                fields=["provider", "external_conversation_id"],
                name="uq_provider_external_conversation",
            ),
            models.UniqueConstraint(
                fields=["conversation", "provider"],
                name="uq_conversation_provider",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.provider.code}:{self.external_conversation_id}"


class ProviderSyncStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    SYNCED = "synced", "Synced"
    FAILED = "failed", "Failed"


class CommunicationMessageProviderRef(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    message = models.ForeignKey(
        "communications.Message",
        on_delete=models.CASCADE,
        related_name="provider_refs",
    )
    provider = models.ForeignKey(
        CommunicationProvider,
        on_delete=models.CASCADE,
        related_name="message_refs",
    )
    external_message_id = models.CharField(max_length=255)
    sync_status = models.CharField(
        max_length=20,
        choices=ProviderSyncStatus.choices,
        default=ProviderSyncStatus.PENDING,
    )
    synced_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "communication_message_provider_refs"
        constraints = [
            models.UniqueConstraint(
                fields=["provider", "external_message_id"],
                name="uq_provider_external_message",
            ),
            models.UniqueConstraint(
                fields=["message", "provider"], name="uq_message_provider_ref"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.provider.code}:{self.external_message_id}"


class CommunicationProviderRoute(TimestampedModel):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    provider = models.ForeignKey(
        CommunicationProvider,
        on_delete=models.PROTECT,
        related_name="routes",
    )
    environment = models.CharField(max_length=30)
    capability = models.CharField(
        max_length=30, choices=CommunicationCapability.choices
    )
    is_enabled = models.BooleanField(default=True)

    class Meta(TimestampedModel.Meta):
        db_table = "communication_provider_routes"
        constraints = [
            models.UniqueConstraint(
                fields=["environment", "capability"],
                name="uq_provider_route_environment_capability",
            )
        ]

    def __str__(self) -> str:
        return f"{self.provider.code}:{self.capability}"


class ProviderEventStatus(models.TextChoices):
    RECEIVED = "received", "Received"
    PROCESSING = "processing", "Processing"
    PROCESSED = "processed", "Processed"
    FAILED = "failed", "Failed"


class CommunicationProviderEvent(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    provider = models.ForeignKey(
        CommunicationProvider,
        on_delete=models.CASCADE,
        related_name="events",
    )
    external_event_id = models.CharField(max_length=255)
    event_type = models.CharField(max_length=100)
    payload = models.JSONField()
    processing_status = models.CharField(
        max_length=20,
        choices=ProviderEventStatus.choices,
        default=ProviderEventStatus.RECEIVED,
    )
    received_at = models.DateTimeField(auto_now_add=True)
    processed_at = models.DateTimeField(null=True, blank=True)
    error_message = models.TextField(null=True, blank=True)  # noqa: DJ001

    class Meta:
        db_table = "communication_provider_events"
        constraints = [
            models.UniqueConstraint(
                fields=["provider", "external_event_id"],
                name="uq_provider_external_event",
            )
        ]
        indexes = [models.Index(fields=["processing_status", "received_at"])]

    def __str__(self) -> str:
        return f"{self.provider.code}:{self.external_event_id}"


class CommunicationCallProviderSession(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    call_session = models.ForeignKey(
        "communications.CallSession",
        on_delete=models.CASCADE,
        related_name="provider_sessions",
    )
    provider = models.ForeignKey(
        CommunicationProvider,
        on_delete=models.PROTECT,
        related_name="call_sessions",
    )
    external_channel_id = models.CharField(max_length=255, null=True, blank=True)  # noqa: DJ001
    external_session_id = models.CharField(max_length=255, null=True, blank=True)  # noqa: DJ001
    session_status = models.CharField(max_length=30, null=True, blank=True)  # noqa: DJ001
    session_metadata = models.JSONField(null=True, blank=True)  # noqa: DJ001
    started_at = models.DateTimeField(null=True, blank=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "communication_call_provider_sessions"
        constraints = [
            models.UniqueConstraint(
                fields=["call_session"],
                name="uq_call_provider_session",
            )
        ]
        indexes = [models.Index(fields=["provider", "external_channel_id"])]

    def __str__(self) -> str:
        return str(self.pk)


class LiveStreamProviderSession(TimestampedModel):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    live_stream_session = models.ForeignKey(
        "communications.LiveStreamSession",
        on_delete=models.CASCADE,
        related_name="provider_sessions",
    )
    provider = models.ForeignKey(
        CommunicationProvider,
        on_delete=models.PROTECT,
        related_name="live_stream_sessions",
    )
    external_channel_id = models.CharField(max_length=255, null=True, blank=True)  # noqa: DJ001
    external_session_id = models.CharField(max_length=255, null=True, blank=True)  # noqa: DJ001
    session_metadata = models.JSONField(null=True, blank=True)  # noqa: DJ001

    class Meta(TimestampedModel.Meta):
        db_table = "live_stream_provider_sessions"
        constraints = [
            models.UniqueConstraint(
                fields=["live_stream_session"],
                name="uq_livestream_provider_session",
            ),
            models.UniqueConstraint(
                fields=["live_stream_session", "provider"],
                name="uq_live_stream_provider_session",
            ),
        ]
        indexes = [models.Index(fields=["provider", "external_channel_id"])]

    def __str__(self) -> str:
        return str(self.pk)
