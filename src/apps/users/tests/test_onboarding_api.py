from typing import TYPE_CHECKING, cast

import pytest
from rest_framework.test import APIClient

from apps.users.models import Gender, Role, User, UserProfile, UserRole

if TYPE_CHECKING:
    from django.contrib.auth.base_user import AbstractBaseUser


def create_onboarding_user(email: str) -> User:
    user = User.create_user(email=email)
    Role.objects.get_or_create(
        code="CLIENT",
        defaults={"name": "Client", "is_system_role": True},
    )
    Role.objects.get_or_create(
        code="CREATOR",
        defaults={"name": "Creator", "is_system_role": True},
    )
    return user


@pytest.mark.django_db
def test_female_creator_replaces_default_client_role() -> None:
    user = create_onboarding_user("female-creator@example.com")
    client_role = Role.objects.get(code="CLIENT")
    UserRole.objects.create(user=user, role=client_role)
    client = APIClient()
    client.force_authenticate(user=cast("AbstractBaseUser", user))

    response = client.post(
        "/api/v1/users/me/onboarding/",
        {"gender": "female", "role": "CREATOR"},
        format="json",
    )

    assert response.status_code == 200
    assert response.data["gender"] == Gender.FEMALE
    assert response.data["onboarding_complete"] is True
    assert response.data["role_codes"] == ["CREATOR"]
    assert UserProfile.objects.get(user=user).gender == Gender.FEMALE
    assert list(
        UserRole.objects.filter(user=user).values_list("role__code", flat=True)
    ) == ["CREATOR"]


@pytest.mark.django_db
def test_male_onboarding_assigns_client_role() -> None:
    user = create_onboarding_user("male-client@example.com")
    client = APIClient()
    client.force_authenticate(user=cast("AbstractBaseUser", user))

    response = client.post(
        "/api/v1/users/me/onboarding/",
        {"gender": "male", "role": "CLIENT"},
        format="json",
    )

    assert response.status_code == 200
    assert response.data["gender"] == Gender.MALE
    assert response.data["role_codes"] == ["CLIENT"]


@pytest.mark.django_db
def test_male_onboarding_rejects_creator_role_without_saving() -> None:
    user = create_onboarding_user("invalid-onboarding@example.com")
    client = APIClient()
    client.force_authenticate(user=cast("AbstractBaseUser", user))

    response = client.post(
        "/api/v1/users/me/onboarding/",
        {"gender": "male", "role": "CREATOR"},
        format="json",
    )

    assert response.status_code == 400
    user.refresh_from_db()
    assert user.onboarding_complete is False
    assert UserProfile.objects.filter(user=user, gender__isnull=False).count() == 0
    assert not UserRole.objects.filter(user=user).exists()


@pytest.mark.django_db
def test_completed_onboarding_cannot_be_changed() -> None:
    user = create_onboarding_user("completed-onboarding@example.com")
    client = APIClient()
    client.force_authenticate(user=cast("AbstractBaseUser", user))
    client.post(
        "/api/v1/users/me/onboarding/",
        {"gender": "male", "role": "CLIENT"},
        format="json",
    )

    response = client.post(
        "/api/v1/users/me/onboarding/",
        {"gender": "female", "role": "CREATOR"},
        format="json",
    )

    assert response.status_code == 400
    assert UserProfile.objects.get(user=user).gender == Gender.MALE
    assert list(
        UserRole.objects.filter(user=user).values_list("role__code", flat=True)
    ) == ["CLIENT"]
