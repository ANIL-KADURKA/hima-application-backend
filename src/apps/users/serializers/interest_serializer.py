from rest_framework import serializers

from apps.users.models import InterestCategory


class InterestCategorySerializer(serializers.ModelSerializer[InterestCategory]):
    class Meta:  # pyright: ignore[reportIncompatibleVariableOverride]
        model = InterestCategory
        fields = [
            "id",
            "code",
            "name",
            "description",
            "display_order",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]
