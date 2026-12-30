from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.communications.models import (
    CallParticipant,
    CallSession,
    CallType,
    Conversation,
    ConversationParticipant,
    ConversationType,
    LiveStreamSession,
    LiveStreamVisibility,
    Message,
)
from apps.users.models import AccountStatus, User
from apps.users.serializers.social_serializer import DirectoryUserWithPhotoSerializer


class ConversationCreateSerializer(serializers.Serializer[dict[str, object]]):
    conversation_type = serializers.ChoiceField(choices=ConversationType.choices)
    participant_ids = serializers.ListField(
        child=serializers.UUIDField(), min_length=1, max_length=99
    )
    title = serializers.CharField(max_length=255, required=False, allow_blank=False)


class MessageCreateSerializer(serializers.Serializer[dict[str, object]]):
    message_text = serializers.CharField(required=False, allow_blank=False)
    message_type = serializers.ChoiceField(
        choices=["text", "image", "video", "audio", "file", "system"],
        default="text",
    )
    client_message_id = serializers.CharField(
        max_length=64, required=False, allow_blank=False
    )
    metadata = serializers.JSONField(required=False)

    def validate(self, attrs: dict[str, object]) -> dict[str, object]:
        if attrs.get("message_type") == "text" and not attrs.get("message_text"):
            raise serializers.ValidationError(
                {"message_text": "This field is required for text messages."}
            )
        return attrs


class ConversationReadSerializer(serializers.Serializer[dict[str, object]]):
    delivered_only = serializers.BooleanField(default=False)
    message_id = serializers.UUIDField()


class CallCreateSerializer(serializers.Serializer[dict[str, object]]):
    call_type = serializers.ChoiceField(choices=["audio", "video"])
    receiver_id = serializers.UUIDField(required=False)
    conversation_id = serializers.UUIDField(required=False)

    def validate(self, attrs: dict[str, object]) -> dict[str, object]:
        has_receiver = "receiver_id" in attrs
        has_conversation = "conversation_id" in attrs
        if has_receiver == has_conversation:
            raise serializers.ValidationError(
                "Provide exactly one of receiver_id or conversation_id."
            )
        return attrs


class CallHistoryQuerySerializer(serializers.Serializer[dict[str, object]]):
    category = serializers.ChoiceField(
        choices=["all", "incoming", "missed", "successful"],
        default="all",
    )
    call_type = serializers.ChoiceField(
        choices=CallType.choices,
        required=False,
    )


class LiveStreamCreateSerializer(serializers.Serializer[dict[str, object]]):
    title = serializers.CharField(max_length=255)
    description = serializers.CharField(required=False, allow_blank=True)
    visibility = serializers.ChoiceField(
        choices=LiveStreamVisibility.choices, default=LiveStreamVisibility.PUBLIC
    )


class ConversationSerializer(serializers.ModelSerializer[Conversation]):
    class Meta:  # pyright: ignore[reportIncompatibleVariableOverride]
        model = Conversation
        fields = ["id", "conversation_type", "title", "created_by", "created_at"]
        read_only_fields = fields


class MessageSerializer(serializers.ModelSerializer[Message]):
    receipt_status = serializers.ChoiceField(
        choices=("sent", "delivered", "read"), read_only=True, default="sent"
    )
    sender_id = serializers.UUIDField(read_only=True)
    sender_name = serializers.SerializerMethodField()

    def get_sender_name(self, message: Message) -> str | None:
        if message.sender.account_status == AccountStatus.DELETED.value:
            return "Deleted account"
        return message.sender.full_name

    class Meta:  # pyright: ignore[reportIncompatibleVariableOverride]
        model = Message
        fields = [
            "id",
            "sender_id",
            "sender_name",
            "message_type",
            "message_text",
            "metadata",
            "sent_at",
            "receipt_status",
        ]
        read_only_fields = fields


class InboxParticipantSerializer(serializers.ModelSerializer[ConversationParticipant]):
    user = DirectoryUserWithPhotoSerializer(read_only=True)

    class Meta:  # pyright: ignore[reportIncompatibleVariableOverride]
        model = ConversationParticipant
        fields = ["user"]


class ConversationPinSerializer(serializers.Serializer[dict[str, object]]):
    is_pinned = serializers.BooleanField()


class ConversationHistorySerializer(serializers.Serializer[dict[str, object]]):
    action = serializers.ChoiceField(choices=("clear", "delete"))


class ConversationInboxSerializer(ConversationSerializer):
    participants = InboxParticipantSerializer(
        source="inbox_participants", many=True, read_only=True
    )
    last_message = serializers.SerializerMethodField()
    last_message_at = serializers.DateTimeField(
        source="visible_last_message_at", read_only=True, allow_null=True
    )
    unread_count = serializers.IntegerField(read_only=True)
    is_pinned = serializers.BooleanField(read_only=True)

    @extend_schema_field(MessageSerializer(allow_null=True))
    def get_last_message(self, conversation: Conversation) -> dict[str, object] | None:
        message = conversation.last_message
        if (
            message is None
            or message.deleted_at is not None
            or getattr(conversation, "visible_last_message_at", None) is None
        ):
            return None
        data = dict(MessageSerializer(message).data)
        data["receipt_status"] = getattr(conversation, "last_receipt_status", "sent")
        return data

    class Meta(ConversationSerializer.Meta):
        fields = [
            *ConversationSerializer.Meta.fields,
            "participants",
            "photo_url",
            "last_message",
            "last_message_at",
            "unread_count",
            "is_pinned",
        ]
        read_only_fields = fields


class CallSessionSerializer(serializers.ModelSerializer[CallSession]):
    class Meta:  # pyright: ignore[reportIncompatibleVariableOverride]
        model = CallSession
        fields = [
            "id",
            "call_type",
            "call_mode",
            "call_status",
            "conversation",
            "caller",
            "receiver",
            "created_at",
        ]
        read_only_fields = fields


class CallHistorySerializer(serializers.ModelSerializer[CallSession]):
    caller_id = serializers.UUIDField(read_only=True)
    receiver_id = serializers.UUIDField(read_only=True, allow_null=True)
    direction = serializers.SerializerMethodField()
    counterparty = serializers.SerializerMethodField()

    class Meta:  # pyright: ignore[reportIncompatibleVariableOverride]
        model = CallSession
        fields = [
            "id",
            "call_type",
            "call_mode",
            "call_status",
            "caller_id",
            "receiver_id",
            "direction",
            "counterparty",
            "answered_at",
            "ended_at",
            "duration_seconds",
            "created_at",
        ]
        read_only_fields = fields

    def get_direction(self, call: CallSession) -> str:
        user = self.context.get("user")
        if call.call_mode != "one_to_one":
            return "group"
        if isinstance(user, User) and call.caller.pk == user.pk:
            return "outgoing"
        return "incoming"

    @extend_schema_field(DirectoryUserWithPhotoSerializer(allow_null=True))
    def get_counterparty(self, call: CallSession) -> dict[str, object] | None:
        user = self.context.get("user")
        if not isinstance(user, User) or call.call_mode != "one_to_one":
            return None
        other_user = call.receiver if call.caller.pk == user.pk else call.caller
        if other_user is None:
            return None
        return dict(DirectoryUserWithPhotoSerializer(other_user).data)


class LiveStreamSerializer(serializers.ModelSerializer[LiveStreamSession]):
    class Meta:  # pyright: ignore[reportIncompatibleVariableOverride]
        model = LiveStreamSession
        fields = [
            "id",
            "host_user",
            "title",
            "description",
            "stream_status",
            "visibility",
            "viewer_count",
            "started_at",
            "created_at",
        ]
        read_only_fields = fields


class ProviderTokenSerializer(serializers.Serializer[dict[str, object]]):
    provider = serializers.CharField()
    token = serializers.CharField()
    app_id = serializers.CharField()
    channel = serializers.CharField(required=False)
    uid = serializers.CharField()
    expires_in = serializers.IntegerField()


class CallDataResponseSerializer(serializers.Serializer[dict[str, object]]):
    id = serializers.UUIDField()
    call_type = serializers.CharField()
    call_mode = serializers.CharField()
    call_status = serializers.CharField()
    conversation = serializers.UUIDField(allow_null=True)
    caller = serializers.UUIDField()
    receiver = serializers.UUIDField(allow_null=True)
    created_at = serializers.DateTimeField()


class CallStartResponseSerializer(serializers.Serializer[dict[str, object]]):
    call = CallDataResponseSerializer()
    provider = serializers.CharField()
    app_id = serializers.CharField()
    token = serializers.CharField()
    room_url = serializers.URLField(allow_null=True, required=False)
    channel = serializers.CharField()
    uid = serializers.CharField()
    expires_in = serializers.IntegerField()


class LiveStreamDataResponseSerializer(serializers.Serializer[dict[str, object]]):
    id = serializers.UUIDField()
    host_user = serializers.UUIDField()
    title = serializers.CharField(allow_null=True)
    description = serializers.CharField(allow_null=True)
    stream_status = serializers.CharField()
    visibility = serializers.CharField()
    viewer_count = serializers.IntegerField()
    started_at = serializers.DateTimeField(allow_null=True)
    created_at = serializers.DateTimeField()


class LiveStreamTokenResponseSerializer(serializers.Serializer[dict[str, object]]):
    stream = LiveStreamDataResponseSerializer()
    provider = serializers.CharField()
    app_id = serializers.CharField()
    token = serializers.CharField()
    room_url = serializers.URLField(allow_null=True, required=False)
    channel = serializers.CharField()
    uid = serializers.CharField()
    expires_in = serializers.IntegerField()


class LiveStreamCohostSerializer(serializers.Serializer[dict[str, object]]):
    user_id = serializers.UUIDField()


class CallParticipantSerializer(serializers.ModelSerializer[CallParticipant]):
    user_id = serializers.UUIDField(read_only=True)

    class Meta:  # pyright: ignore[reportIncompatibleVariableOverride]
        model = CallParticipant
        fields = [
            "user_id",
            "participant_role",
            "participant_status",
            "joined_at",
            "left_at",
        ]
        read_only_fields = fields


class CallDetailsResponseSerializer(serializers.Serializer[dict[str, object]]):
    call = CallDataResponseSerializer()
    participants = CallParticipantSerializer(many=True)
    provider = serializers.CharField(allow_null=True)
    room_url = serializers.URLField(allow_null=True)
    duration_seconds = serializers.IntegerField()
