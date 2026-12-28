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


class InterestCategorySelectionSerializer(serializers.Serializer[dict[str, object]]):
    category_ids = serializers.PrimaryKeyRelatedField(
        many=True,
        allow_empty=True,
        queryset=InterestCategory.objects.filter(is_active=True),
    )

    def validate_category_ids(
        self, categories: list[InterestCategory]
    ) -> list[InterestCategory]:
        category_ids = [category.pk for category in categories]
        if len(category_ids) != len(set(category_ids)):
            raise serializers.ValidationError("Select each category only once.")
        return categories


class SelectedInterestCategoriesSerializer(serializers.Serializer[dict[str, object]]):
    categories = InterestCategorySerializer(many=True, read_only=True)
