import logging
import re
from typing import cast
from uuid import UUID, uuid4

import httpx
from django.conf import settings
from django.core.files.uploadedfile import UploadedFile
from rest_framework.exceptions import APIException, ValidationError

logger = logging.getLogger(__name__)


class PhotoStorageUnavailable(APIException):
    status_code = 503
    default_detail = "Profile photo storage is unavailable."
    default_code = "photo_storage_unavailable"


def _endpoint(action: str) -> str:
    cloud = settings.CLOUDINARY_CLOUD_NAME
    if not (
        re.fullmatch(r"[A-Za-z0-9_-]+", cloud)
        and settings.CLOUDINARY_API_KEY
        and settings.CLOUDINARY_API_SECRET
    ):
        logger.warning("Profile photo storage is not configured")
        raise PhotoStorageUnavailable()
    return f"https://api.cloudinary.com/v1_1/{cloud}/image/{action}"


def _auth() -> tuple[str, str]:
    return (settings.CLOUDINARY_API_KEY, settings.CLOUDINARY_API_SECRET)


def upload_profile_photo(user_id: UUID, photo: UploadedFile) -> tuple[str, str]:
    public_id = f"kanya/profiles/{user_id}/{uuid4().hex}"
    try:
        result = httpx.post(
            _endpoint("upload"),
            auth=_auth(),
            files={
                "file": (
                    photo.name or "profile",
                    cast("bytes", photo.read()),
                    photo.content_type or "application/octet-stream",
                )
            },
            data={
                "public_id": public_id,
                "overwrite": "false",
                "allowed_formats": "jpg,jpeg,png,webp",
                "transformation": "c_fill,g_auto,h_512,w_512",
                "format": "jpg",
            },
            timeout=15,
        )
        if result.status_code == 400:
            raise ValidationError({"photo": "Choose a valid JPEG, PNG, or WebP image."})
        result.raise_for_status()
        payload = result.json()
        url = payload.get("secure_url") if isinstance(payload, dict) else None
        if isinstance(url, str) and url.startswith("https://"):
            return url, public_id
    except (httpx.HTTPError, ValueError):
        logger.warning("Profile photo upload failed")
    delete_profile_photo(public_id)
    raise PhotoStorageUnavailable()


def delete_profile_photo(public_id: str) -> None:
    if not public_id:
        return
    try:
        httpx.post(
            _endpoint("destroy"),
            auth=_auth(),
            data={"public_id": public_id, "invalidate": "true"},
            timeout=5,
        ).raise_for_status()
    except (httpx.HTTPError, PhotoStorageUnavailable):
        logger.warning("Could not clean up replaced profile photo %s", public_id)
