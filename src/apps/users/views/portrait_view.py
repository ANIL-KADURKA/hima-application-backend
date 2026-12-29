from __future__ import annotations

import json
from datetime import date
from typing import TYPE_CHECKING, cast
from uuid import UUID

from django.db import IntegrityError, transaction
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import AuthenticationFailed, ValidationError
from rest_framework.parsers import JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import BaseThrottle, ScopedRateThrottle
from rest_framework.views import APIView

from apps.authentication.authentication import SessionTokenAuthentication
from apps.users.models import (
    AppLanguage,
    SystemRoleCode,
    User,
    UserPreferences,
    UserProfile,
    UserRole,
)
from apps.users.services.cloudinary_photos import (
    delete_profile_photo,
    upload_profile_photo,
)
from apps.users.services.jonna_options import JONNA_CHOICES

if TYPE_CHECKING:
    from django.core.files.uploadedfile import UploadedFile
    from rest_framework.request import Request


class AvatarOptionsSerializer(serializers.Serializer[dict[str, int]]):
    hair = serializers.IntegerField(min_value=0, max_value=50)
    skin = serializers.IntegerField(min_value=0, max_value=7)
    outfit = serializers.IntegerField(min_value=0, max_value=64)
    accessory = serializers.IntegerField(min_value=0, max_value=9)
    beard = serializers.IntegerField(min_value=0, max_value=16)
    expression = serializers.IntegerField(min_value=0, max_value=32, required=False)


class JonnaAvatarSerializer(serializers.Serializer[dict[str, object]]):
    seed = serializers.CharField(max_length=64, allow_blank=True, trim_whitespace=False)
    choices = serializers.DictField(
        child=serializers.CharField(max_length=48, trim_whitespace=False)
    )

    def validate_choices(self, value: dict[str, str]) -> dict[str, str]:
        for key, option in value.items():
            if key not in JONNA_CHOICES or option not in JONNA_CHOICES[key]:
                raise ValidationError({key: "Invalid Jonna option."})
        return value


class PortraitUpdateSerializer(serializers.Serializer[dict[str, object]]):
    user_name = serializers.RegexField(r"^[A-Za-z0-9_]{4,10}$", required=False)
    full_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    display_name = serializers.CharField(
        max_length=100, required=False, allow_blank=True
    )
    phone_number = serializers.RegexField(r"^\+[1-9]\d{7,14}$", required=False)
    date_of_birth = serializers.DateField(required=False, allow_null=True)
    bio = serializers.CharField(max_length=500, required=False, allow_blank=True)
    preferred_language_id = serializers.UUIDField(required=False)
    spoken_language_ids = serializers.ListField(
        child=serializers.UUIDField(), required=False, allow_empty=True
    )
    portrait_mode = serializers.ChoiceField(
        choices=["photo", "avatar", "default"], required=False
    )
    avatar_config = serializers.JSONField(required=False)
    photo = serializers.FileField(required=False)
    remove_photo = serializers.BooleanField(required=False)

    def validate_phone_number(self, value: str) -> str:
        user = self.context.get("user")
        if isinstance(user, User) and user.phone_number:
            raise ValidationError("Phone number cannot be changed after it is added.")
        return value

    def validate_date_of_birth(self, value: date | None) -> date | None:
        if value is not None and value > date.today():
            raise ValidationError("Date of birth cannot be in the future.")
        return value

    def validate_preferred_language_id(self, value: UUID) -> UUID:
        if not AppLanguage.objects.filter(pk=value, is_active=True).exists():
            raise ValidationError("Choose an available language.")
        return value

    def validate_spoken_language_ids(self, value: list[UUID]) -> list[UUID]:
        unique_ids = list(dict.fromkeys(value))
        available_count = AppLanguage.objects.filter(
            pk__in=unique_ids, is_active=True
        ).count()
        if available_count != len(unique_ids):
            raise ValidationError("Choose only available languages.")
        return unique_ids

    def validate_photo(self, photo: UploadedFile) -> UploadedFile:
        if photo.size is None or photo.size > 5 * 1024 * 1024:
            raise ValidationError("Choose a photo under 5 MB.")
        if photo.content_type not in {"image/jpeg", "image/png", "image/webp"}:
            raise ValidationError("Choose a JPEG, PNG, or WebP image.")
        return photo

    def validate_avatar_config(self, value: object) -> dict[str, object]:
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except ValueError as exc:
                raise ValidationError("Invalid avatar options.") from exc
        if isinstance(value, dict) and "style" in value:
            if value["style"] != "jonna":
                raise ValidationError("Invalid avatar style.")
            jonna = JonnaAvatarSerializer(data=value)
            jonna.is_valid(raise_exception=True)
            return {**jonna.validated_data, "style": "jonna"}

        options = AvatarOptionsSerializer(data=value)
        options.is_valid(raise_exception=True)
        return dict(options.validated_data)


class LanguageOptionSerializer(serializers.Serializer[dict[str, object]]):
    id = serializers.UUIDField()
    code = serializers.CharField()
    name = serializers.CharField()
    native_name = serializers.CharField(allow_null=True)


class PortraitResponseSerializer(serializers.Serializer[dict[str, object]]):
    user_name = serializers.CharField(allow_null=True)
    full_name = serializers.CharField(allow_null=True)
    display_name = serializers.CharField(allow_null=True)
    email = serializers.EmailField(allow_null=True)
    phone_number = serializers.CharField(allow_null=True)
    gender = serializers.CharField(allow_null=True)
    date_of_birth = serializers.DateField(allow_null=True)
    bio = serializers.CharField(allow_null=True)
    preferred_language = LanguageOptionSerializer(allow_null=True)
    spoken_languages = LanguageOptionSerializer(many=True)
    available_languages = LanguageOptionSerializer(many=True)
    portrait_mode = serializers.ChoiceField(choices=["photo", "avatar", "default"])
    photo_url = serializers.URLField(allow_null=True)
    avatar_config = serializers.JSONField(allow_null=True)
    avatar_catalog = serializers.ChoiceField(choices=["client", "creator"])


def _user(request: Request) -> User:
    if not isinstance(request.user, User):
        raise AuthenticationFailed("Authentication is required.")
    return request.user


def _avatar_catalog(user: User) -> str:
    creator = UserRole.objects.filter(
        user=user, role__code=SystemRoleCode.CREATOR, role__is_active=True
    ).exists()
    return "creator" if creator else "client"


def _portrait(user: User, profile: UserProfile, catalog: str) -> Response:
    mode = profile.portrait_mode
    if (mode == "photo" and not profile.profile_photo_url) or (
        mode == "avatar" and not profile.avatar_config
    ):
        mode = "default"
    preferences = (
        UserPreferences.objects.filter(user=user).select_related("language").first()
    )
    preferred_language = preferences.language if preferences is not None else None
    available_languages = AppLanguage.objects.filter(is_active=True)
    language_options = [
        {
            "id": language.id,
            "code": language.language_code,
            "name": language.language_name,
            "native_name": language.native_name,
        }
        for language in available_languages
    ]
    selected_language = (
        {
            "id": preferred_language.id,
            "code": preferred_language.language_code,
            "name": preferred_language.language_name,
            "native_name": preferred_language.native_name,
        }
        if preferred_language is not None
        else None
    )
    spoken_languages = [
        {
            "id": language.id,
            "code": language.language_code,
            "name": language.language_name,
            "native_name": language.native_name,
        }
        for language in profile.languages.filter(is_active=True)
    ]
    return Response(
        PortraitResponseSerializer(
            {
                "user_name": user.user_name,
                "full_name": user.full_name,
                "display_name": profile.display_name,
                "email": user.email,
                "phone_number": user.phone_number,
                "gender": profile.gender,
                "date_of_birth": profile.date_of_birth,
                "bio": profile.bio,
                "preferred_language": selected_language,
                "spoken_languages": spoken_languages,
                "available_languages": language_options,
                "portrait_mode": mode,
                "photo_url": profile.profile_photo_url,
                "avatar_config": profile.avatar_config,
                "avatar_catalog": catalog,
            }
        ).data
    )


class ProfilePortraitView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated]
    parser_classes = [JSONParser, MultiPartParser]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "profile_portrait_write"

    def get_throttles(self) -> list[BaseThrottle]:
        if self.request.method in {"GET", "HEAD", "OPTIONS"}:
            self.throttle_scope = "profile_portrait_read"
        return super().get_throttles()

    @extend_schema(responses=PortraitResponseSerializer, tags=["users"])
    def get(self, request: Request) -> Response:
        user = _user(request)
        profile, _ = UserProfile.objects.get_or_create(
            user=user, defaults={"display_name": user.full_name}
        )
        return _portrait(user, profile, _avatar_catalog(user))

    @extend_schema(
        request=PortraitUpdateSerializer,
        responses=PortraitResponseSerializer,
        tags=["users"],
    )
    def patch(self, request: Request) -> Response:
        user = _user(request)
        serializer = PortraitUpdateSerializer(data=request.data, context={"user": user})
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        photo = cast("UploadedFile | None", data.get("photo"))
        remove_photo = data.get("remove_photo") is True
        if photo is not None and remove_photo:
            raise ValidationError({"photo": "Choose either replace or remove."})

        catalog = _avatar_catalog(user)
        avatar = cast("dict[str, int] | None", data.get("avatar_config"))
        uploaded_id = ""
        try:
            with transaction.atomic():
                user = User.objects.select_for_update().get(pk=user.pk)
                if not user.is_active:
                    raise AuthenticationFailed("This account is unavailable.")
                profile, _ = UserProfile.objects.select_for_update().get_or_create(
                    user=user, defaults={"display_name": user.full_name}
                )
                if (
                    isinstance(username := data.get("user_name"), str)
                    and username != user.user_name
                ):
                    if (
                        User.objects.exclude(pk=user.pk)
                        .filter(user_name__iexact=username)
                        .exists()
                    ):
                        raise ValidationError(
                            {"user_name": "That username is already taken."}
                        )
                    user.user_name = username
                user_fields: list[str] = []
                if "user_name" in data:
                    user_fields.append("user_name")
                if isinstance(full_name := data.get("full_name"), str):
                    user.full_name = full_name.strip() or None
                    user_fields.append("full_name")
                if isinstance(phone_number := data.get("phone_number"), str):
                    if user.phone_number:
                        raise ValidationError(
                            {
                                "phone_number": (
                                    "Phone number cannot be changed after it is added."
                                )
                            }
                        )
                    user.phone_number = phone_number
                    user_fields.append("phone_number")
                if user_fields:
                    user.save(update_fields=[*user_fields, "updated_at"])
                mode = str(data.get("portrait_mode", profile.portrait_mode))
                if avatar is not None:
                    profile.avatar_config = {**avatar, "catalog": catalog}
                if isinstance(display_name := data.get("display_name"), str):
                    profile.display_name = display_name.strip() or None
                if "date_of_birth" in data:
                    profile.date_of_birth = cast("date | None", data["date_of_birth"])
                if isinstance(bio := data.get("bio"), str):
                    profile.bio = bio.strip() or None
                if isinstance(language_id := data.get("preferred_language_id"), UUID):
                    language = AppLanguage.objects.get(pk=language_id, is_active=True)
                    preferences, _ = (
                        UserPreferences.objects.select_for_update().get_or_create(
                            user=user
                        )
                    )
                    preferences.language = language
                    preferences.save(update_fields=["language", "updated_at"])
                spoken_language_ids = data.get("spoken_language_ids")
                if isinstance(spoken_language_ids, list):
                    profile.languages.set(
                        AppLanguage.objects.filter(
                            pk__in=spoken_language_ids, is_active=True
                        )
                    )
                if mode == "avatar" and not profile.avatar_config:
                    raise ValidationError(
                        {"portrait_mode": "Create an avatar before selecting it."}
                    )
                old_photo_id = profile.photo_public_id
                if photo is not None:
                    profile.profile_photo_url, uploaded_id = upload_profile_photo(
                        user.pk, photo
                    )
                    profile.photo_public_id = uploaded_id
                elif remove_photo:
                    profile.profile_photo_url = None
                    profile.photo_public_id = ""
                if mode == "photo" and not profile.profile_photo_url:
                    mode = "default"
                profile.portrait_mode = mode
                profile.save(
                    update_fields=[
                        "avatar_config",
                        "display_name",
                        "date_of_birth",
                        "bio",
                        "portrait_mode",
                        "profile_photo_url",
                        "photo_public_id",
                        "updated_at",
                    ]
                )
                if old_photo_id and old_photo_id != profile.photo_public_id:
                    transaction.on_commit(lambda: delete_profile_photo(old_photo_id))
        except IntegrityError as exc:
            delete_profile_photo(uploaded_id)
            field = "phone_number" if "phone_number" in data else "user_name"
            message = (
                "That phone number is already in use."
                if field == "phone_number"
                else "That username is already taken."
            )
            raise ValidationError({field: message}) from exc
        except Exception:
            delete_profile_photo(uploaded_id)
            raise
        return _portrait(user, profile, catalog)
