from rest_framework import serializers

from apps.users.models import Role, User


class UserAdminSerializer(serializers.ModelSerializer[User]):
    role_codes = serializers.SerializerMethodField()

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
            "created_at",
        ]
        read_only_fields = fields

    def get_role_codes(self, user: User) -> list[str]:
        from apps.users.models import UserRole

        return list(
            UserRole.objects.filter(user=user, role__is_active=True).values_list(
                "role__code", flat=True
            )
        )


class UserStatusActionSerializer(serializers.Serializer[dict[str, str]]):
    action = serializers.ChoiceField(choices=["suspend", "restore"])
    reason = serializers.CharField(max_length=80, required=False, allow_blank=False)


class UserRoleActionSerializer(serializers.Serializer[dict[str, str]]):
    role_code = serializers.ChoiceField(choices=["ADMIN", "CREATOR", "CLIENT"])


class RoleSerializer(serializers.ModelSerializer[Role]):
    class Meta:  # pyright: ignore[reportIncompatibleVariableOverride]
        model = Role
        fields = ["id", "name", "code", "description", "is_system_role", "is_active"]
        read_only_fields = fields
