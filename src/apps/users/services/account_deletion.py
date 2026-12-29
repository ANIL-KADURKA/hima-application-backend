from dataclasses import asdict, dataclass
from datetime import datetime
from uuid import UUID

from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from apps.authentication.models import (
    AuthChallenge,
    AuthSecurityEvent,
    LoginHistory,
    UserAuthProvider,
    UserSession,
)
from apps.communications.models import (
    CommunicationProviderIdentity,
    ContactBlock,
    ConversationParticipant,
)
from apps.payments.models import (
    CreatorEarningsTransaction,
    PaymentOrder,
    PaymentOrderStatus,
    PaymentRefund,
    RefundStatus,
    Wallet,
    WalletTransaction,
    WalletTransactionType,
)
from apps.users.models import (
    AccountStatus,
    FriendRequest,
    Friendship,
    User,
    UserFollow,
    UserPreferences,
    UserProfile,
    UserRole,
)
from apps.users.permissions import IsAdminUser, has_role_permission
from apps.users.services.cloudinary_photos import delete_profile_photo


@dataclass(frozen=True)
class DeletionStatus:
    status: str
    coin_balance: int
    earnings_balance_paise: int
    payment_pending: bool
    requested_at: datetime | None
    reason: str
    reason_details: str

    @property
    def settlement_required(self) -> bool:
        return (
            self.coin_balance != 0
            or self.earnings_balance_paise != 0
            or self.payment_pending
        )

    def payload(self) -> dict[str, object]:
        return {**asdict(self), "settlement_required": self.settlement_required}


def get_deletion_status(user: User) -> DeletionStatus:
    coins = Wallet.objects.filter(user=user).values_list("balance", flat=True).first()
    earnings: int = CreatorEarningsTransaction.objects.filter(creator=user).aggregate(
        total=Sum("amount_paise", default=0)
    )["total"]
    pending = (
        PaymentOrder.objects.filter(
            Q(
                status__in=(
                    PaymentOrderStatus.CREATED.value,
                    PaymentOrderStatus.PENDING.value,
                )
            )
            | Q(status=PaymentOrderStatus.PAID.value, fulfilled_at__isnull=True),
            user=user,
        ).exists()
        or PaymentRefund.objects.filter(
            order__user=user, status=RefundStatus.PENDING.value
        ).exists()
    )
    status = "ready"
    if user.deleted_at is not None:
        status = "deleted"
    elif user.deletion_requested_at is not None:
        status = "pending"
    return DeletionStatus(
        status,
        coins or 0,
        earnings,
        pending,
        user.deletion_requested_at,
        user.deletion_reason,
        user.deletion_reason_details,
    )


@transaction.atomic
def request_account_deletion(
    user_id: UUID,
    reason: str | None,
    *,
    reason_details: str = "",
    confirmed_balances: tuple[int, int] | None = None,
) -> DeletionStatus:
    user = User.objects.select_for_update(no_key=True).filter(pk=user_id).first()
    if user is None:
        raise NotFound("Account not found.")
    if user.deleted_at is not None:
        return get_deletion_status(user)
    if has_role_permission(user, IsAdminUser.permission_code):
        raise PermissionDenied("Administrator accounts must be managed separately.")
    if user.deletion_requested_at is None:
        if reason is None:
            raise ValidationError("This account has not requested deletion.")
        user.deletion_requested_at = timezone.now()
    if reason is not None:
        user.deletion_reason = reason
        user.deletion_reason_details = reason_details
        user.save(
            update_fields=[
                "deletion_requested_at",
                "deletion_reason",
                "deletion_reason_details",
                "updated_at",
            ]
        )

    status = get_deletion_status(user)
    if confirmed_balances is not None:
        if confirmed_balances != (status.coin_balance, status.earnings_balance_paise):
            raise ValidationError(
                {"confirmed_balances": "Review your updated balance before deleting."}
            )
        if status.payment_pending or status.earnings_balance_paise < 0:
            return status
        _forfeit_balances(user, status)
    elif status.settlement_required:
        return status

    _remove_account_data(user)
    return get_deletion_status(user)


@transaction.atomic
def cancel_account_deletion(user_id: UUID) -> None:
    User.objects.select_for_update().filter(pk=user_id, deleted_at__isnull=True).update(
        deletion_requested_at=None,
        deletion_reason="",
        deletion_reason_details="",
        updated_at=timezone.now(),
    )


def _forfeit_balances(user: User, status: DeletionStatus) -> None:
    if status.coin_balance > 0:
        wallet = Wallet.objects.select_for_update().get(user=user)
        if wallet.balance != status.coin_balance:
            raise ValidationError(
                {"confirmed_balances": "Review your updated balance before deleting."}
            )
        wallet.balance = 0
        wallet.save(update_fields=["balance", "updated_at"])
        WalletTransaction.objects.create(
            wallet=wallet,
            transaction_type=WalletTransactionType.ADJUSTMENT,
            amount=-status.coin_balance,
            balance_after=0,
            description="Balance forfeited on account deletion",
        )
    if status.earnings_balance_paise > 0:
        CreatorEarningsTransaction.objects.create(
            creator=user,
            amount_paise=-status.earnings_balance_paise,
            description="Earnings forfeited on account deletion",
        )


def _remove_account_data(user: User) -> None:
    now = timezone.now()
    ConversationParticipant.objects.filter(user=user, is_active=True).update(
        is_active=False, left_at=now, unread_count=0
    )
    profile = UserProfile.objects.filter(user=user).first()
    if profile is not None:
        photo_id = profile.photo_public_id
        profile.delete()
        if photo_id:
            transaction.on_commit(lambda: delete_profile_photo(photo_id))

    UserPreferences.objects.filter(user=user).delete()
    UserAuthProvider.objects.filter(user=user).delete()
    UserSession.objects.filter(user=user).delete()
    AuthChallenge.objects.filter(user=user).delete()
    LoginHistory.objects.filter(user=user).delete()
    AuthSecurityEvent.objects.filter(user=user).delete()
    UserRole.objects.filter(user=user).delete()
    ContactBlock.objects.filter(Q(blocker=user) | Q(blocked=user)).delete()
    FriendRequest.objects.filter(Q(sender=user) | Q(receiver=user)).delete()
    Friendship.objects.filter(Q(user_low=user) | Q(user_high=user)).delete()
    UserFollow.objects.filter(Q(follower=user) | Q(followed=user)).delete()
    CommunicationProviderIdentity.objects.filter(user=user).delete()
    User.objects.filter(referred_by=user).update(referred_by=None)

    # Keep a pseudonymous key for payment, earnings and call records.
    User.objects.filter(pk=user.pk).update(
        full_name=None,
        user_name=None,
        email=None,
        phone_number=None,
        is_email_verified=False,
        is_phone_verified=False,
        referral_code=None,
        referred_by=None,
        last_login_at=None,
        onboarding_complete=False,
        account_status=AccountStatus.DELETED,
        deleted_at=now,
        updated_at=now,
    )
    user.deleted_at = now
