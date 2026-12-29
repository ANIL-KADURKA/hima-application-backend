from __future__ import annotations

import uuid
from typing import ClassVar

from django.core.validators import MinLengthValidator
from django.db import models
from django.db.models.functions import Lower

from apps.core.models import TimestampedModel


class AccountStatus(models.TextChoices):
    ACTIVE = "active", "Active"
    INACTIVE = "inactive", "Inactive"
    SUSPENDED = "suspended", "Suspended"
    DELETED = "deleted", "Deleted"


class AccountDeletionReason(models.TextChoices):
    NO_LONGER_USE = "no_longer_use", "I no longer use Kanya"
    PRIVACY = "privacy", "Privacy concerns"
    EXPERIENCE = "experience", "I had a bad experience"
    TECHNICAL = "technical", "Technical issues"
    OTHER = "other", "Other"
    PREFER_NOT_TO_SAY = "prefer_not_to_say", "Prefer not to say"


class User(TimestampedModel):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    full_name = models.CharField(max_length=150, null=True, blank=True)  # noqa: DJ001
    user_name = models.CharField(
        max_length=15,
        unique=True,
        null=True,
        blank=True,
        validators=[MinLengthValidator(4)],
    )  # noqa: DJ001
    email = models.EmailField(max_length=255, unique=True, null=True, blank=True)  # noqa: DJ001
    phone_number = models.CharField(max_length=20, unique=True, null=True, blank=True)  # noqa: DJ001
    account_status = models.CharField(
        max_length=20,
        choices=AccountStatus.choices,
        default=AccountStatus.ACTIVE,
    )
    is_email_verified = models.BooleanField(default=False)
    is_phone_verified = models.BooleanField(default=False)
    onboarding_complete = models.BooleanField(default=False)
    referral_code = models.CharField(max_length=20, unique=True, null=True, blank=True)  # noqa: DJ001
    referred_by = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="referrals",
    )
    deletion_requested_at = models.DateTimeField(null=True, blank=True)
    deletion_reason = models.CharField(
        max_length=24, choices=AccountDeletionReason.choices, blank=True, default=""
    )
    deletion_reason_details = models.TextField(max_length=500, blank=True, default="")
    deleted_at = models.DateTimeField(null=True, blank=True)
    last_login_at = models.DateTimeField(null=True, blank=True)

    USERNAME_FIELD: ClassVar[str] = "email"
    REQUIRED_FIELDS: ClassVar[list[str]] = []

    class Meta(TimestampedModel.Meta):
        abstract = False
        db_table = "users"
        constraints = [
            models.UniqueConstraint(
                Lower("user_name"), name="users_user_name_ci_unique"
            ),
        ]

    @classmethod
    def create_user(
        cls,
        email: str | None = None,
        phone_number: str | None = None,
        full_name: str | None = None,
        referred_by: User | None = None,
    ) -> User:
        if email is None and phone_number is None:
            raise ValueError("A user must have an email address or phone number.")

        normalized_email = email.strip().casefold() if email else None
        user = cls(
            email=normalized_email,
            phone_number=phone_number,
            full_name=full_name,
            referred_by=referred_by,
        )
        user.save()
        return user

    @property
    def is_active(self) -> bool:
        return self.account_status == AccountStatus.ACTIVE

    @property
    def is_authenticated(self) -> bool:
        return True

    @property
    def is_anonymous(self) -> bool:
        return False

    def get_username(self) -> str:
        return self.email or self.phone_number or str(self.pk)

    def __str__(self) -> str:
        return self.email or self.phone_number or str(self.pk)
