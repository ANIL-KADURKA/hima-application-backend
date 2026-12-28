import uuid

from django.conf import settings
from django.db import models

from apps.core.models import TimestampedModel
from apps.users.models.interest_model import InterestCategory, UserProfileInterest


class Gender(models.TextChoices):
    MALE = "male", "Male"
    FEMALE = "female", "Female"
    OTHER = "other", "Other"
    PREFER_NOT_TO_SAY = "prefer_not_to_say", "Prefer not to say"


class UserProfile(TimestampedModel):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="profile",
    )
    display_name = models.CharField(max_length=100, null=True, blank=True)  # noqa: DJ001
    date_of_birth = models.DateField(null=True, blank=True)
    gender = models.CharField(  # noqa: DJ001
        max_length=30,
        choices=Gender.choices,
        null=True,
        blank=True,
    )
    profile_photo_url = models.TextField(null=True, blank=True)  # noqa: DJ001
    photo_public_id = models.CharField(max_length=255, blank=True, default="")
    portrait_mode = models.CharField(
        max_length=10,
        choices=[
            ("photo", "Photo"),
            ("avatar", "Custom avatar"),
            ("default", "KANYA default"),
        ],
        default="photo",
    )
    avatar_config = models.JSONField(null=True, blank=True)
    bio = models.TextField(null=True, blank=True)  # noqa: DJ001
    country_code = models.CharField(max_length=5, null=True, blank=True)  # noqa: DJ001
    interests = models.ManyToManyField(
        InterestCategory,
        through=UserProfileInterest,
        related_name="profiles",
    )
    languages = models.ManyToManyField(
        "users.AppLanguage",
        related_name="speaker_profiles",
        blank=True,
    )

    class Meta(TimestampedModel.Meta):
        abstract = False
        db_table = "user_profiles"

    @property
    def public_photo_url(self) -> str | None:
        return self.profile_photo_url if self.portrait_mode == "photo" else None

    @property
    def public_avatar_config(self) -> dict[str, object] | None:
        return self.avatar_config if self.portrait_mode == "avatar" else None

    @property
    def public_default_portrait(self) -> str:
        if self.public_photo_url or self.public_avatar_config:
            return "neutral"
        return "female" if self.gender == Gender.FEMALE else "male"

    def __str__(self) -> str:
        return f"Profile for {self.user.pk}"


class UserPreferences(TimestampedModel):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="preferences",
    )
    language = models.ForeignKey(
        "users.AppLanguage",
        on_delete=models.SET_NULL,
        related_name="user_preferences",
        null=True,
        blank=True,
    )
    notification_enabled = models.BooleanField(default=True)
    sound_enabled = models.BooleanField(default=True)
    audio_calls_enabled = models.BooleanField(default=True)
    video_calls_enabled = models.BooleanField(default=True)
    dnd_enabled = models.BooleanField(default=False)
    dnd_until = models.DateTimeField(null=True, blank=True)

    class Meta(TimestampedModel.Meta):
        abstract = False
        db_table = "user_preferences"

    def __str__(self) -> str:
        return f"Preferences for {self.user.pk}"
