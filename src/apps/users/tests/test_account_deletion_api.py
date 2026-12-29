from datetime import timedelta
from typing import TYPE_CHECKING, cast
from uuid import uuid4

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.authentication.models import UserAuthProvider, UserSession
from apps.authentication.utils.access_tokens import encode_access_token
from apps.communications.daos.impl.django_communications_dao import (
    DjangoCommunicationsDAO,
)
from apps.communications.models import ConversationType
from apps.payments.models import (
    CreatorEarningsTransaction,
    PaymentOrder,
    PaymentOrderStatus,
    Wallet,
    WalletTransaction,
)
from apps.users.models import AccountStatus, Role, User, UserProfile, UserRole

if TYPE_CHECKING:
    from django.contrib.auth.base_user import AbstractBaseUser

URL = "/api/v1/users/me/deletion/"
QUEUE = "/api/v1/admin/account-deletions/"
CONFIRM = {"reason": "privacy", "confirm": True}


def authenticate(api: APIClient, user: User) -> None:
    api.force_authenticate(user=cast("AbstractBaseUser", user))


@pytest.mark.django_db
def test_deletion_requires_confirmation_and_revokes_access() -> None:
    user = User.create_user(email="delete@example.com", full_name="Private name")
    profile = UserProfile.objects.create(user=user, bio="Private bio")
    UserAuthProvider.objects.create(
        user=user, provider="google", provider_user_id="test-google-id"
    )
    session = UserSession.objects.create(
        user=user, device_id="test", expires_at=timezone.now() + timedelta(hours=1)
    )
    order = PaymentOrder.objects.create(
        user=user,
        package_code="package",
        package_name="Coin package",
        coins=10,
        amount="20.00",
        status=PaymentOrderStatus.PAID,
        fulfilled_at=timezone.now(),
        idempotency_key=uuid4(),
    )
    peer = User.create_user(email="peer@example.com")
    UserRole.objects.create(user=peer, role=Role.objects.get(code="CLIENT"))
    dao = DjangoCommunicationsDAO()
    chat = dao.create_conversation(
        user, [peer.pk], ConversationType.ONE_TO_ONE.value, None
    )
    peer_message = dao.create_message(peer, chat.pk, {"message_text": "Keep"})
    message = dao.create_message(user, chat.pk, {"message_text": "Keep too"})
    api = APIClient()
    token = encode_access_token(str(session.pk), str(user.pk))
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    assert (
        api.post(URL, {"reason": "invalid", "confirm": True}, format="json").status_code
        == 400
    )
    assert (
        api.post(URL, {**CONFIRM, "confirm": False}, format="json").status_code == 400
    )
    assert api.get(URL).data["status"] == "ready"
    result = api.post(URL, CONFIRM, format="json")
    assert result.status_code == 200
    assert result.data["status"] == "deleted"
    assert api.get("/api/v1/users/me/").status_code == 401

    user.refresh_from_db()
    message.refresh_from_db()
    chat.refresh_from_db()
    assert user.account_status == AccountStatus.DELETED.value
    assert user.email is None and user.full_name is None
    assert user.deletion_reason == "privacy"
    assert not UserProfile.objects.filter(pk=profile.pk).exists()
    assert not UserAuthProvider.objects.filter(user=user).exists()
    assert PaymentOrder.objects.filter(pk=order.pk, user=user).exists()
    assert message.deleted_at is None and message.message_text == "Keep too"
    assert chat.last_message == message
    assert list(dao.list_messages(peer, chat.pk)) == [message, peer_message]

    authenticate(api, peer)
    inbox = api.get("/api/v1/communications/conversations/")
    assert inbox.status_code == 200
    contact = inbox.data[0]["participants"][0]["user"]
    assert contact["display_name"] == "Deleted account"
    assert contact["is_deleted"] is True
    assert (
        api.post(
            f"/api/v1/communications/conversations/{chat.pk}/messages/",
            {"message_text": "Unavailable"},
            format="json",
        ).status_code
        == 403
    )


@pytest.mark.django_db
def test_balances_are_preserved_and_admin_cannot_complete_until_settled() -> None:
    user = User.create_user(email="balances@example.com")
    admin = User.create_user(email="deletion-review@example.com")
    UserRole.objects.create(user=admin, role=Role.objects.get(code="ADMIN"))
    wallet = Wallet.objects.create(user=user, balance=15)
    CreatorEarningsTransaction.objects.create(
        creator=user, amount_paise=12_500, description="Recorded earnings"
    )
    api = APIClient()
    authenticate(api, user)
    result = api.post(URL, CONFIRM, format="json")
    assert result.status_code == 202
    assert result.data["coin_balance"] == 15
    assert result.data["earnings_balance_paise"] == 12_500
    assert api.get(QUEUE).status_code == 403
    user.refresh_from_db()
    assert api.get(URL).data["status"] == "pending"

    authenticate(api, admin)
    assert api.get(QUEUE).data[0]["id"] == str(user.pk)
    path = f"{QUEUE}{user.pk}/complete/"
    assert api.post(path).status_code == 202
    wallet.refresh_from_db()
    assert wallet.balance == 15
    wallet.balance = 0
    wallet.save(update_fields=["balance"])
    CreatorEarningsTransaction.objects.create(
        creator=user, amount_paise=-12_500, description="Settled earnings"
    )
    assert api.post(path).data["status"] == "deleted"
    assert api.get(QUEUE).data == []
    assert CreatorEarningsTransaction.objects.filter(creator=user).count() == 2


@pytest.mark.django_db
def test_pending_payment_holds_deletion_and_user_can_cancel_request() -> None:
    user = User.create_user(email="pending-payment@example.com")
    order = PaymentOrder.objects.create(
        user=user,
        package_code="package",
        package_name="Coin package",
        coins=10,
        amount="20.00",
        status=PaymentOrderStatus.PENDING,
        idempotency_key=uuid4(),
    )
    api = APIClient()
    authenticate(api, user)
    result = api.post(URL, CONFIRM, format="json")
    assert result.status_code == 202
    assert result.data["payment_pending"] is True
    assert api.delete(URL).status_code == 204
    assert api.get(URL).data["status"] == "ready"
    assert PaymentOrder.objects.filter(
        pk=order.pk, status=PaymentOrderStatus.PENDING
    ).exists()


@pytest.mark.django_db
def test_other_reason_requires_a_trimmed_explanation() -> None:
    user = User.create_user(email="other-reason@example.com")
    api = APIClient()
    authenticate(api, user)
    body = {**CONFIRM, "reason": "other"}

    assert api.post(URL, body, format="json").status_code == 400
    short = api.post(
        URL, {**body, "reason_details": "         too short         "}, format="json"
    )
    assert short.status_code == 400
    valid = api.post(
        URL, {**body, "reason_details": "  A detailed account issue.  "}, format="json"
    )
    assert valid.status_code == 200
    user.refresh_from_db()
    assert user.deletion_reason_details == "A detailed account issue."


@pytest.mark.django_db
def test_deletion_forfeits_only_the_balances_confirmed_by_the_user() -> None:
    user = User.create_user(email="balance-confirmation@example.com")
    wallet = Wallet.objects.create(user=user, balance=15)
    CreatorEarningsTransaction.objects.create(
        creator=user, amount_paise=12_500, description="Call earnings"
    )
    api = APIClient()
    authenticate(api, user)

    stale = api.post(
        URL,
        {
            **CONFIRM,
            "confirmed_balances": {
                "coin_balance": 14,
                "earnings_balance_paise": 12_500,
            },
        },
        format="json",
    )
    assert stale.status_code == 400
    wallet.refresh_from_db()
    user.refresh_from_db()
    assert wallet.balance == 15
    assert user.deletion_requested_at is None

    response = api.post(
        URL,
        {
            **CONFIRM,
            "confirmed_balances": {
                "coin_balance": 15,
                "earnings_balance_paise": 12_500,
            },
        },
        format="json",
    )
    assert response.status_code == 200
    assert response.data["status"] == "deleted"
    assert response.data["coin_balance"] == response.data["earnings_balance_paise"] == 0
    wallet.refresh_from_db()
    assert wallet.balance == 0
    assert WalletTransaction.objects.get(wallet=wallet).amount == -15
    assert CreatorEarningsTransaction.objects.filter(
        creator=user, amount_paise=-12_500
    ).exists()
