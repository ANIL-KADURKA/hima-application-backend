from rest_framework import serializers

from apps.users.models import AppLanguage, InterestCategory, User, UserProfile


class UserProfileSerializer(serializers.ModelSerializer[UserProfile]):
    interests = serializers.PrimaryKeyRelatedField(
        many=True,
        queryset=InterestCategory.objects.filter(is_active=True),
        required=False,
    )
    languages = serializers.PrimaryKeyRelatedField(
        many=True,
        queryset=AppLanguage.objects.filter(is_active=True),
        required=False,
    )

    class Meta:  # pyright: ignore[reportIncompatibleVariableOverride]
        model = UserProfile
        fields = [
            "display_name",
            "date_of_birth",
            "gender",
            "profile_photo_url",
            "bio",
            "country_code",
            "interests",
            "languages",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["profile_photo_url", "created_at", "updated_at"]


class PublicUserProfileSerializer(serializers.ModelSerializer[User]):
    display_name = serializers.SerializerMethodField()
    profile_photo_url = serializers.SerializerMethodField()
    avatar_config = serializers.JSONField(
        source="profile.public_avatar_config",
        read_only=True,
        allow_null=True,
        default=None,
    )
    bio = serializers.SerializerMethodField()
    languages = serializers.SerializerMethodField()
    interests = serializers.SerializerMethodField()

    class Meta:  # pyright: ignore[reportIncompatibleVariableOverride]
        model = User
        fields = [
            "id",
            "full_name",
            "user_name",
            "display_name",
            "profile_photo_url",
            "avatar_config",
            "bio",
            "languages",
            "interests",
        ]
        read_only_fields = fields

    @staticmethod
    def _profile(user: User) -> UserProfile | None:
        return getattr(user, "profile", None)

    def get_display_name(self, user: User) -> str | None:
        profile = self._profile(user)
        if profile is not None and profile.display_name:
            return profile.display_name
        return user.full_name

    def get_profile_photo_url(self, user: User) -> str | None:
        profile = self._profile(user)
        return profile.public_photo_url if profile is not None else None

    def get_bio(self, user: User) -> str | None:
        profile = self._profile(user)
        return profile.bio if profile is not None else None

    def get_languages(self, user: User) -> list[str]:
        profile = self._profile(user)
        if profile is None:
            return []
        return list(
            profile.languages.filter(is_active=True).values_list(
                "language_name", flat=True
            )
        )

    def get_interests(self, user: User) -> list[str]:
        profile = self._profile(user)
        if profile is None:
            return []
        return list(
            profile.interests.filter(is_active=True)
            .order_by("display_order", "name")
            .values_list("name", flat=True)
        )
