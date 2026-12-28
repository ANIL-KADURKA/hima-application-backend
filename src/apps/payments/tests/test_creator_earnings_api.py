from typing import TYPE_CHECKING, cast

import pytest
from rest_framework.test import APIClient

from apps.payments.models import CreatorEarningsTransaction, Wallet
from apps.users.models import Role, User, UserRole

if TYPE_CHECKING:
    from django.contrib.auth.base_user import AbstractBaseUser


def create_user(email: str, role: str) -> User:
    user = User.create_user(email=email)
    UserRole.objects.create(user=user, role=Role.objects.get(code=role))
    return user


@pytest.mark.django_db
def test_earnings_use_own_rupee_ledger_without_converting_wallet_coins() -> None:
    creator = create_user("creator-earnings@example.com", "CREATOR")
    other_creator = create_user("other-earnings@example.com", "CREATOR")
    Wallet.objects.create(user=creator, balance=1000)
    CreatorEarningsTransaction.objects.create(
        creator=other_creator, amount_paise=50_000, description="Other creator credit"
    )
    client = APIClient()
    client.force_authenticate(user=cast("AbstractBaseUser", creator))
    url = "/api/v1/payments/creator/earnings/"

    empty = client.get(url)
    assert empty.status_code == 200
    assert empty.data == {
        "balance_paise": 0,
        "minimum_withdrawal_paise": 50_000,
        "transactions": [],
    }

    credit = CreatorEarningsTransaction.objects.create(
        creator=creator, amount_paise=125_50, description="Earnings credit"
    )
    debit = CreatorEarningsTransaction.objects.create(
        creator=creator, amount_paise=-25_00, description="Adjustment"
    )
    result = client.get(url)
    assert result.status_code == 200
    assert result.data["balance_paise"] == 100_50
    assert [entry["id"] for entry in result.data["transactions"]] == [
        str(debit.pk),
        str(credit.pk),
    ]
    assert client.get("/api/v1/payments/wallet/").data == {"balance": 1000}


@pytest.mark.django_db
def test_client_cannot_access_creator_earnings() -> None:
    user = create_user("client-wallet@example.com", "CLIENT")
    client = APIClient()
    client.force_authenticate(user=cast("AbstractBaseUser", user))

    assert client.get("/api/v1/payments/creator/earnings/").status_code == 403


@pytest.mark.django_db
def test_creator_earnings_uses_admin_configured_withdrawal_minimum() -> None:
    admin = create_user("withdrawal-admin@example.com", "ADMIN")
    creator = create_user("withdrawal-creator@example.com", "CREATOR")
    client = APIClient()
    client.force_authenticate(user=cast("AbstractBaseUser", admin))
    pricing_url = "/api/v1/communications/admin/coin-pricing/"
    pricing = client.get(pricing_url).data
    pricing["minimum_withdrawal_inr"] = "754.35"
    assert client.put(pricing_url, pricing, format="json").status_code == 200

    client.force_authenticate(user=cast("AbstractBaseUser", creator))
    response = client.get("/api/v1/payments/creator/earnings/")
    assert response.status_code == 200
    assert response.data["minimum_withdrawal_paise"] == 75_435
