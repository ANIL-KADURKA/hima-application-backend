import uuid

from django.conf import settings
from django.db import models

from apps.core.models import TimestampedModel


class ContactBlockScope(models.TextChoices):
    BOTH = "both", "Calls and messages"
    CALLS = "calls", "Calls only"
    MESSAGES = "messages", "Messages only"


class ContactBlock(TimestampedModel):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    blocker = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="contact_blocks",
    )
    blocked = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="contact_blocks_received",
    )
    scope = models.CharField(max_length=8, choices=ContactBlockScope.choices)

    class Meta(TimestampedModel.Meta):
        db_table = "contact_blocks"
        constraints = [
            models.UniqueConstraint(
                fields=["blocker", "blocked"], name="uq_contact_block_pair"
            ),
            models.CheckConstraint(
                condition=~models.Q(blocker=models.F("blocked")),
                name="contact_block_distinct_users",
            ),
            models.CheckConstraint(
                condition=models.Q(scope__in=ContactBlockScope.values),
                name="contact_block_valid_scope",
            ),
        ]

    def __str__(self) -> str:
        return str(self.pk)
