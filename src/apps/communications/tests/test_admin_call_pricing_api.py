from typing import TYPE_CHECKING, cast

import pytest
from rest_framework.test import APIClient

from apps.users.models import Role, User, UserRole

if TYPE_CHECKING:
    from django.contrib.auth.base_user import AbstractBaseUser

URL = "/api/v1/communications/admin/coin-pricing/"
UPDATED_PRICING = {
    "coin_value_inr": "0.75",
    "audio_coins_per_minute": 12,
    "video_coins_per_minute": 24,
    "creator_share_percent": "72.25",
    "minimum_withdrawal_inr": "750.00",
}


@pytest.mark.django_db
def test_admin_can_read_defaults_and_persist_pricing() -> None:
    admin = User.objects.create()
    UserRole.objects.create(user=admin, role=Role.objects.get(code="ADMIN"))
    client = APIClient()
    client.force_authenticate(user=cast("AbstractBaseUser", admin))

    assert client.get(URL).data == {
        "coin_value_inr": "0.50",
        "audio_coins_per_minute": 10,
        "video_coins_per_minute": 20,
        "creator_share_percent": "70.00",
        "platform_share_percent": "30.00",
        "minimum_withdrawal_inr": "500.00",
    }

    updated = client.put(URL, UPDATED_PRICING, format="json")
    assert updated.status_code == 200
    expected = {**UPDATED_PRICING, "platform_share_percent": "27.75"}
    assert updated.data == expected
    assert client.get(URL).data == expected

    invalid = client.put(
        URL, {**UPDATED_PRICING, "creator_share_percent": "100.01"}, format="json"
    )
    assert invalid.status_code == 400
    assert client.get(URL).data == expected


@pytest.mark.django_db
def test_only_admins_can_access_pricing_configuration() -> None:
    client = APIClient()
    assert client.get(URL).status_code == 401

    user = User.objects.create()
    UserRole.objects.create(user=user, role=Role.objects.get(code="CLIENT"))
    client.force_authenticate(user=cast("AbstractBaseUser", user))
    assert client.get(URL).status_code == 403
    assert client.put(URL, UPDATED_PRICING, format="json").status_code == 403
