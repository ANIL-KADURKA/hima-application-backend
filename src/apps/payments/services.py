from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from django.db import transaction
from django.utils import timezone

from apps.payments.models import (
    CoinPackage,
    CoinPurchase,
    PaymentAttempt,
    PaymentAttemptStatus,
    PaymentOrder,
    PaymentOrderStatus,
    PurchaseStatus,
    ReferralMilestone,
    Wallet,
    WalletTransaction,
    WalletTransactionType,
)
from apps.payments.referrals import settle_referrals
from apps.users.models import User


class PaymentConflictError(ValueError):
    pass


class PaymentVerificationError(ValueError):
    pass


@dataclass(frozen=True)
class PaymentConfirmation:
    provider_payment_id: str
    amount: Decimal
    currency: str
    payment_method: str = ""
    bank_reference: str = ""
    paid_at: datetime | None = None


@transaction.atomic
def create_payment_order(
    *, user: User, package: CoinPackage, idempotency_key: UUID
) -> tuple[PaymentOrder, bool]:
    user = User.objects.select_for_update(no_key=True).get(pk=user.pk)
    if not user.is_active or user.deletion_requested_at is not None:
        raise PaymentConflictError(
            "Coin purchases are unavailable while account deletion is pending."
        )
    order, created = PaymentOrder.objects.get_or_create(
        user=user,
        idempotency_key=idempotency_key,
        defaults={
            "package": package,
            "package_code": package.code,
            "package_name": package.name,
            "coins": package.total_coins,
            "amount": package.price_inr,
            "currency": "INR",
        },
    )
    if not created:
        if order.package != package:
            raise PaymentConflictError(
                "This idempotency key was already used for another package."
            )
        return order, False

    CoinPurchase.objects.create(
        user=user,
        package=package,
        order=order,
        package_name=order.package_name,
        coins=order.coins,
        amount_inr=order.amount,
        status=PurchaseStatus.PENDING,
    )
    return order, True


@transaction.atomic
def attach_payment_session(
    *,
    order_id: UUID,
    provider: str,
    provider_order_id: str,
    payment_session_id: str,
) -> PaymentOrder:
    order = PaymentOrder.objects.select_for_update().get(pk=order_id)
    order.provider = provider
    order.provider_order_id = provider_order_id
    order.payment_session_id = payment_session_id
    order.status = PaymentOrderStatus.PENDING
    order.save(
        update_fields=[
            "provider",
            "provider_order_id",
            "payment_session_id",
            "status",
            "updated_at",
        ]
    )
    CoinPurchase.objects.filter(order=order).update(
        provider=provider,
        updated_at=timezone.now(),
    )
    return order


@transaction.atomic
def fulfil_paid_order(
    *, order_id: UUID, confirmation: PaymentConfirmation
) -> PaymentOrder:
    user = User.objects.select_for_update(of=("self",), no_key=True).get(
        payment_orders__pk=order_id
    )
    order = PaymentOrder.objects.select_for_update().get(pk=order_id)
    _validate_confirmation(order, confirmation)

    paid_at = confirmation.paid_at or timezone.now()
    existing_attempt = PaymentAttempt.objects.filter(
        provider_payment_id=confirmation.provider_payment_id
    ).first()
    if existing_attempt is not None and existing_attempt.order != order:
        raise PaymentVerificationError(
            "The provider payment is already linked to another order."
        )
    PaymentAttempt.objects.update_or_create(
        provider_payment_id=confirmation.provider_payment_id,
        defaults={
            "order": order,
            "status": PaymentAttemptStatus.SUCCESS,
            "amount": confirmation.amount,
            "currency": confirmation.currency,
            "payment_method": confirmation.payment_method,
            "bank_reference": confirmation.bank_reference,
            "paid_at": paid_at,
        },
    )

    if order.fulfilled_at is not None:
        return order

    if user.deleted_at is not None:
        raise PaymentVerificationError(
            "Payment received for a deleted account. Settlement review required."
        )
    wallet, _ = Wallet.objects.get_or_create(user=user)
    wallet = Wallet.objects.select_for_update().get(pk=wallet.pk)
    wallet.balance += order.coins
    wallet.save(update_fields=["balance", "updated_at"])

    WalletTransaction.objects.create(
        wallet=wallet,
        transaction_type=WalletTransactionType.PURCHASE,
        amount=order.coins,
        balance_after=wallet.balance,
        description=f"Purchased {order.package_name}",
        reference_id=order.id,
    )

    order.status = PaymentOrderStatus.PAID
    order.paid_at = paid_at
    order.fulfilled_at = timezone.now()
    order.save(update_fields=["status", "paid_at", "fulfilled_at", "updated_at"])

    CoinPurchase.objects.filter(order=order).update(
        status=PurchaseStatus.COMPLETED,
        provider=order.provider,
        provider_reference=confirmation.provider_payment_id,
        updated_at=timezone.now(),
    )
    settle_referrals([user.pk], ReferralMilestone.PURCHASE)
    return order


def _validate_confirmation(
    order: PaymentOrder, confirmation: PaymentConfirmation
) -> None:
    if confirmation.amount != order.amount:
        raise PaymentVerificationError("Payment amount does not match the order.")
    if confirmation.currency.upper() != order.currency:
        raise PaymentVerificationError("Payment currency does not match the order.")
    if order.status in {
        PaymentOrderStatus.CANCELLED,
        PaymentOrderStatus.EXPIRED,
        PaymentOrderStatus.REFUNDED,
    }:
        raise PaymentVerificationError(f"A {order.status} order cannot be fulfilled.")
