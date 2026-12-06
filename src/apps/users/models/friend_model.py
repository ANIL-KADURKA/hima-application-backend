import uuid

from django.conf import settings
from django.db import models
from django.db.models import F, Q


class FriendRequestStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    ACCEPTED = "accepted", "Accepted"
    REJECTED = "rejected", "Rejected"
    CANCELLED = "cancelled", "Cancelled"


class FriendRequest(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="sent_friend_requests",
        db_column="sender_user_id",
    )
    receiver = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="received_friend_requests",
        db_column="receiver_user_id",
    )
    status = models.CharField(
        max_length=20,
        choices=FriendRequestStatus.choices,
        default=FriendRequestStatus.PENDING,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    responded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "friend_requests"
        constraints = [
            models.UniqueConstraint(
                fields=["sender", "receiver"], name="uq_friend_request_pair"
            ),
            models.CheckConstraint(
                condition=~Q(sender=F("receiver")),
                name="ck_friend_request_not_self",
            ),
        ]
        indexes = [models.Index(fields=["receiver", "status"])]

    def __str__(self) -> str:
        return f"{self.sender.pk}:{self.receiver.pk}:{self.status}"


class Friendship(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user_low = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="friendships_as_low_user",
        db_column="user_low_id",
    )
    user_high = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="friendships_as_high_user",
        db_column="user_high_id",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "friendships"
        constraints = [
            models.UniqueConstraint(
                fields=["user_low", "user_high"], name="uq_friendship_pair"
            ),
            models.CheckConstraint(
                condition=Q(user_low__lt=F("user_high")),
                name="ck_friendship_user_order",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.user_low.pk}:{self.user_high.pk}"
