import uuid

from django.db import models

from apps.core.models import TimestampedModel


class InterestCategory(TimestampedModel):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    code = models.SlugField(max_length=50, unique=True)
    name = models.CharField(max_length=100)
    description = models.TextField(null=True, blank=True)  # noqa: DJ001
    display_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta(TimestampedModel.Meta):
        abstract = False
        db_table = "interest_categories"
        ordering = ["display_order", "name"]

    def __str__(self) -> str:
        return self.name


class UserProfileInterest(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    profile = models.ForeignKey(
        "users.UserProfile",
        on_delete=models.CASCADE,
        related_name="interest_links",
        db_column="profile_id",
    )
    category = models.ForeignKey(
        InterestCategory,
        on_delete=models.PROTECT,
        related_name="profile_interests",
        db_column="category_id",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "user_profile_interests"
        constraints = [
            models.UniqueConstraint(
                fields=["profile", "category"],
                name="uq_profile_interest_category",
            )
        ]
        indexes = [models.Index(fields=["category", "profile"])]

    def __str__(self) -> str:
        return f"{self.profile.pk}:{self.category.pk}"
