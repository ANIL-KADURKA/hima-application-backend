from rest_framework import serializers

from apps.users.models import Gender, SystemRoleCode, User, UserProfile, UserRole


class UserSelfSerializer(serializers.ModelSerializer[User]):
    role_codes = serializers.SerializerMethodField()
    gender = serializers.SerializerMethodField()

    class Meta:  # pyright: ignore[reportIncompatibleVariableOverride]
        model = User
        fields = [
            "id",
            "full_name",
            "user_name",
            "email",
            "phone_number",
            "account_status",
            "role_codes",
            "gender",
            "onboarding_complete",
            "is_email_verified",
            "is_phone_verified",
            "created_at",
        ]
        read_only_fields = [
            "id",
            "email",
            "phone_number",
            "account_status",
            "role_codes",
            "gender",
            "onboarding_complete",
            "is_email_verified",
            "is_phone_verified",
            "created_at",
        ]

    def get_role_codes(self, user: User) -> list[str]:
        return list(
            UserRole.objects.filter(user=user, role__is_active=True).values_list(
                "role__code", flat=True
            )
        )

    def get_gender(self, user: User) -> str | None:
        profile = UserProfile.objects.filter(user=user).first()
        return profile.gender if profile is not None else None


class CompleteOnboardingSerializer(serializers.Serializer[dict[str, str]]):
    gender = serializers.ChoiceField(choices=[Gender.MALE, Gender.FEMALE])
    role = serializers.ChoiceField(choices=SystemRoleCode.choices)

    def validate(self, attrs: dict[str, str]) -> dict[str, str]:
        if (
            attrs["gender"] == Gender.MALE.value
            and attrs["role"] != SystemRoleCode.CLIENT.value
        ):
            raise serializers.ValidationError(
                {"role": "Male users must be assigned the CLIENT role."}
            )
        return attrs


class AuthenticatedUserSerializer(serializers.Serializer[dict[str, str | None]]):
    id = serializers.CharField()
    full_name = serializers.CharField(allow_null=True)
    email = serializers.EmailField(allow_null=True)
    phone_number = serializers.CharField(allow_null=True)
