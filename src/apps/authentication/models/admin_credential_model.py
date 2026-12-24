from typing import TYPE_CHECKING

from django.conf import settings
from django.db import models

from apps.core.models import TimestampedModel

if TYPE_CHECKING:
    from uuid import UUID


class AdminCredential(TimestampedModel):
    if TYPE_CHECKING:
        user_id: UUID

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="admin_credential",
    )
    username = models.CharField(max_length=64, unique=True)
    password_hash = models.CharField(max_length=256)

    class Meta(TimestampedModel.Meta):
        abstract = False
        db_table = "admin_credentials"
