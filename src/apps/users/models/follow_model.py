import uuid

from django.conf import settings
from django.db import models
from django.db.models import F, Q


class UserFollow(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    follower = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="following_relationships",
        db_column="follower_user_id",
    )
    followed = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="follower_relationships",
        db_column="followed_user_id",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "user_follows"
        constraints = [
            models.UniqueConstraint(
                fields=["follower", "followed"], name="uq_user_follow_pair"
            ),
            models.CheckConstraint(
                condition=~Q(follower=F("followed")),
                name="ck_user_follow_not_self",
            ),
        ]
        indexes = [
            models.Index(fields=["follower", "created_at"]),
            models.Index(fields=["followed", "created_at"]),
        ]

    def __str__(self) -> str:
        return f"{self.follower.pk}:{self.followed.pk}"
