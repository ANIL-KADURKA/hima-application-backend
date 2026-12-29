from rest_framework import serializers

from apps.users.models import (
    AccountStatus,
    FriendRequest,
    FriendRequestStatus,
    User,
    UserProfile,
)


class DirectoryUserSerializer(serializers.ModelSerializer[User]):
    class Meta:  # pyright: ignore[reportIncompatibleVariableOverride]
        model = User
        fields = ["id", "full_name", "user_name"]
        read_only_fields = fields


class DirectoryUserWithPhotoSerializer(DirectoryUserSerializer):
    display_name = serializers.SerializerMethodField()
    is_deleted = serializers.SerializerMethodField()

    profile_photo_url = serializers.CharField(
        source="profile.public_photo_url",
        read_only=True,
        allow_null=True,
        default=None,
    )

    avatar_config = serializers.JSONField(
        source="profile.public_avatar_config",
        read_only=True,
        allow_null=True,
        default=None,
    )

    default_portrait = serializers.ChoiceField(
        choices=["female", "male", "neutral"],
        source="profile.public_default_portrait",
        read_only=True,
        allow_null=True,
        default=None,
    )

    class Meta(DirectoryUserSerializer.Meta):
        fields = [
            *DirectoryUserSerializer.Meta.fields,
            "display_name",
            "is_deleted",
            "profile_photo_url",
            "avatar_config",
            "default_portrait",
        ]
        read_only_fields = fields

    def get_is_deleted(self, user: User) -> bool:
        return user.account_status == AccountStatus.DELETED.value

    def get_display_name(self, user: User) -> str | None:
        if self.get_is_deleted(user):
            return "Deleted account"
        profile = getattr(user, "profile", None)
        if isinstance(profile, UserProfile) and profile.display_name:
            return profile.display_name
        return user.full_name


class RecentCreatorSerializer(DirectoryUserWithPhotoSerializer):
    joined_at = serializers.DateTimeField(read_only=True)

    class Meta(DirectoryUserWithPhotoSerializer.Meta):
        fields = [*DirectoryUserWithPhotoSerializer.Meta.fields, "joined_at"]
        read_only_fields = fields


class FriendRequestCreateSerializer(serializers.Serializer[dict[str, object]]):
    receiver_id = serializers.UUIDField()


class FriendRequestQuerySerializer(serializers.Serializer[dict[str, object]]):
    direction = serializers.ChoiceField(
        choices=["incoming", "outgoing", "all"], default="incoming"
    )
    status = serializers.ChoiceField(
        choices=FriendRequestStatus.choices,
        required=False,
    )


class FriendsQuerySerializer(serializers.Serializer[dict[str, object]]):
    category = serializers.SlugField(max_length=50, required=False)


class DirectoryQuerySerializer(serializers.Serializer[dict[str, object]]):
    category = serializers.SlugField(max_length=50, required=False)
    sort = serializers.ChoiceField(choices=["all", "new"], default="all")


class FriendRequestSerializer(serializers.ModelSerializer[FriendRequest]):
    sender = DirectoryUserWithPhotoSerializer(read_only=True)
    receiver = DirectoryUserWithPhotoSerializer(read_only=True)

    class Meta:  # pyright: ignore[reportIncompatibleVariableOverride]
        model = FriendRequest
        fields = ["id", "sender", "receiver", "status", "created_at", "responded_at"]
        read_only_fields = fields
