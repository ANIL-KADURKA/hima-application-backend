from datetime import timedelta
from decimal import Decimal
from typing import TYPE_CHECKING, cast
from uuid import uuid4

import pytest
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.authentication.daos.impl.django_authentication_dao import (
    DjangoAuthenticationDAO,
)
from apps.authentication.dtos.authentication_dto import VerifiedIdentity
from apps.communications.daos.impl.django_communications_dao import (
    DjangoCommunicationsDAO,
)
from apps.communications.models import (
    CallMode,
    CallParticipant,
    CallSession,
    CallStatus,
)
from apps.payments.models import (
    CoinPackage,
    CreatorEarningsTransaction,
    ReferralReward,
    Wallet,
    WalletTransaction,
    WalletTransactionType,
)
from apps.payments.services import (
    PaymentConfirmation,
    create_payment_order,
    fulfil_paid_order,
)
from apps.users.models import Role, User, UserRole

if TYPE_CHECKING:
    from django.contrib.auth.base_user import AbstractBaseUser

ADMIN_PATH = "/api/v1/payments/admin/referrals/"
SUMMARY_PATH = "/api/v1/payments/referrals/"


def actor(role: str, label: str) -> tuple[User, APIClient]:
    user = User.create_user(email=f"{label}@example.com")
    UserRole.objects.create(user=user, role=Role.objects.get(code=role))
    api = APIClient()
    api.force_authenticate(user=cast("AbstractBaseUser", user))
    return user, api


def configure(
    api: APIClient,
    role: str,
    milestone: str,
    amount: int,
    invitee_role: str = "CLIENT",
) -> None:
    response = api.put(
        ADMIN_PATH,
        {
            "role": role,
            "invitee_role": invitee_role,
            "enabled": True,
            "reward_amount": amount,
            "milestone": milestone,
            "required_calls": 2,
            "minimum_call_seconds": 60,
        },
        format="json",
    )
    assert response.status_code == 200


def sign_up(code: str, label: str) -> User:
    return DjangoAuthenticationDAO().resolve_identity(
        VerifiedIdentity(
            provider="google",
            provider_user_id=label,
            email=f"{label}@example.com",
            email_verified=True,
        ),
        code,
    )


def finish_onboarding(invitee: User, role: str) -> None:
    api = APIClient()
    api.force_authenticate(user=cast("AbstractBaseUser", invitee))
    response = api.post(
        "/api/v1/users/me/onboarding/",
        {"gender": "female", "role": role},
        format="json",
    )
    assert response.status_code == 200


@pytest.mark.django_db
def test_client_gets_coins_once_after_verified_signup_and_role_selection() -> None:
    inviter, api = actor("CLIENT", "referring-client")
    _, admin = actor("ADMIN", "referrals-admin")
    assert api.get(ADMIN_PATH).status_code == 403
    assert api.get(SUMMARY_PATH).data["code"] is None
    configure(admin, "CLIENT", "signup", 50)
    code = api.get(SUMMARY_PATH).data["code"]
    assert code == api.get(SUMMARY_PATH).data["code"]

    invitee = sign_up(code.lower(), "invited-client")
    assert invitee.referred_by == inviter
    assert sign_up(code, "invited-client") == invitee
    assert api.get(SUMMARY_PATH).data["awaiting_role_count"] == 1
    assert not WalletTransaction.objects.filter(wallet__user=inviter).exists()
    finish_onboarding(invitee, "CLIENT")
    finish_onboarding(invitee, "CLIENT")
    assert Wallet.objects.get(user=inviter).balance == 50
    credit = WalletTransaction.objects.get(wallet__user=inviter)
    assert credit.amount == 50
    assert credit.transaction_type == WalletTransactionType.REWARD
    assert api.get(SUMMARY_PATH).data["total_earned"] == 50


@pytest.mark.django_db
def test_creator_gets_snapshotted_reward_after_two_qualifying_calls() -> None:
    inviter, api = actor("CREATOR", "referring-creator")
    _, admin = actor("ADMIN", "referrals-admin")
    configure(admin, "CREATOR", "purchase", 2500)
    configure(admin, "CREATOR", "calls", 1200, "CREATOR")
    invitee = sign_up(api.get(SUMMARY_PATH).data["code"], "invited-account")
    assert api.get(SUMMARY_PATH).data["awaiting_role_count"] == 1
    configure(admin, "CREATOR", "signup", 2000, "CREATOR")
    finish_onboarding(invitee, "CREATOR")
    selected = ReferralReward.objects.get(invitee=invitee)
    assert selected.invitee_role == "CREATOR"
    assert selected.milestone == "calls"
    assert selected.reward_amount == 1200
    peer, _ = actor("CREATOR", "call-peer")
    now = timezone.now()
    ReferralReward.objects.filter(invitee=invitee).update(
        activated_at=now - timedelta(minutes=5)
    )
    dao = DjangoCommunicationsDAO()

    for seconds, expected in [(20, 0), (70, 1), (75, 2)]:
        started = now - timedelta(seconds=seconds)
        call = CallSession.objects.create(
            caller=invitee,
            receiver=peer,
            call_type="audio",
            call_status=CallStatus.ACCEPTED,
            call_mode=CallMode.ONE_TO_ONE,
            started_at=started,
            answered_at=started,
        )
        CallParticipant.objects.create(
            call_session=call, user=invitee, participant_status="joined"
        )
        dao.end_call(invitee, call)
        dao.end_call(invitee, call)
        assert api.get(SUMMARY_PATH).data["referrals"][0]["progress"] == expected

    assert CreatorEarningsTransaction.objects.get(creator=inviter).amount_paise == 1200
    assert api.get(SUMMARY_PATH).data["paid_count"] == 1
    assert api.get("/api/v1/payments/creator/earnings/").data["balance_paise"] == 1200


@pytest.mark.django_db
def test_onboarding_reward_waits_for_successful_completion() -> None:
    inviter, api = actor("CLIENT", "onboarding-inviter")
    _, admin = actor("ADMIN", "referrals-admin")
    configure(admin, "CLIENT", "onboarding", 25)
    invitee = sign_up(api.get(SUMMARY_PATH).data["code"], "onboarding-invitee")
    assert api.get(SUMMARY_PATH).data["awaiting_role_count"] == 1
    assert not WalletTransaction.objects.filter(wallet__user=inviter).exists()

    invitee_api = APIClient()
    invitee_api.force_authenticate(user=cast("AbstractBaseUser", invitee))
    path = "/api/v1/users/me/onboarding/"
    for _ in range(2):
        response = invitee_api.post(
            path, {"gender": "male", "role": "CLIENT"}, format="json"
        )
        assert response.status_code == 200

    assert WalletTransaction.objects.get(wallet__user=inviter).amount == 25


@pytest.mark.django_db
def test_purchase_reward_waits_for_verified_fulfilment() -> None:
    inviter, api = actor("CREATOR", "purchase-inviter")
    _, admin = actor("ADMIN", "referrals-admin")
    configure(admin, "CREATOR", "purchase", 1500)
    configure(admin, "CREATOR", "signup", 5000, "CREATOR")
    invitee = sign_up(api.get(SUMMARY_PATH).data["code"], "purchase-invitee")
    finish_onboarding(invitee, "CLIENT")
    selected = ReferralReward.objects.get(invitee=invitee)
    assert selected.invitee_role == "CLIENT"
    assert selected.milestone == "purchase"
    package = CoinPackage.objects.create(
        code="referral-test",
        name="Test package",
        base_coins=20,
        price_inr=Decimal("9.00"),
    )
    order, _ = create_payment_order(
        user=invitee, package=package, idempotency_key=uuid4()
    )
    assert not CreatorEarningsTransaction.objects.filter(creator=inviter).exists()

    confirmation = PaymentConfirmation(
        provider_payment_id="referral-paid",
        amount=order.amount,
        currency=order.currency,
    )
    fulfil_paid_order(order_id=order.pk, confirmation=confirmation)
    fulfil_paid_order(order_id=order.pk, confirmation=confirmation)
    assert CreatorEarningsTransaction.objects.get(creator=inviter).amount_paise == 1500
    assert Wallet.objects.get(user=invitee).balance == 20


@pytest.mark.django_db
def test_admin_cannot_save_coin_purchase_for_creator_invitees() -> None:
    _, admin = actor("ADMIN", "referrals-admin")
    pairs = {
        (rule["role"], rule["invitee_role"]) for rule in admin.get(ADMIN_PATH).data
    }
    assert pairs == {
        ("CLIENT", "CLIENT"),
        ("CLIENT", "CREATOR"),
        ("CREATOR", "CLIENT"),
        ("CREATOR", "CREATOR"),
    }
    response = admin.put(
        ADMIN_PATH,
        {
            "role": "CREATOR",
            "invitee_role": "CREATOR",
            "enabled": True,
            "reward_amount": 1000,
            "milestone": "purchase",
            "required_calls": 1,
            "minimum_call_seconds": 60,
        },
        format="json",
    )
    assert response.status_code == 400


@pytest.mark.django_db
def test_disabled_audience_never_inherits_the_other_audience_reward() -> None:
    inviter, api = actor("CREATOR", "referring-creator")
    _, admin = actor("ADMIN", "referrals-admin")
    configure(admin, "CREATOR", "purchase", 1000)
    code = api.get(SUMMARY_PATH).data["code"]
    invitee = sign_up(code, "creator-invitee-with-no-rule")
    finish_onboarding(invitee, "CREATOR")
    assert not ReferralReward.objects.filter(invitee=invitee).exists()
    assert not CreatorEarningsTransaction.objects.filter(creator=inviter).exists()
    assert api.get(SUMMARY_PATH).data["awaiting_role_count"] == 0


@pytest.mark.django_db
def test_referral_summary_returns_the_configured_share_url() -> None:
    _, api = actor("CLIENT", "share-client")
    _, admin = actor("ADMIN", "share-admin")
    configure(admin, "CLIENT", "signup", 50)
    with override_settings(REFERRAL_SHARE_URL=""):
        summary = api.get(SUMMARY_PATH)
        assert summary.status_code == 200
        assert summary.data["code"]
        assert summary.data["share_url"] is None
    url = "https://example.com/install"
    with override_settings(REFERRAL_SHARE_URL=url):
        summary = api.get(SUMMARY_PATH)
        assert summary.status_code == 200
        assert summary.data["share_url"] == url
