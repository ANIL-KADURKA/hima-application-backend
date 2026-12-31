from uuid import UUID, uuid4

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from apps.communications.models import CallMode, CallSession, CallStatus
from apps.payments.models import (
    CreatorEarningsTransaction,
    PaymentOrder,
    PaymentOrderStatus,
    ReferralAudienceRule,
    ReferralMilestone,
    ReferralReward,
    Wallet,
    WalletTransaction,
    WalletTransactionType,
)
from apps.users.models import SystemRoleCode, User, UserRole


def referral_role(user: User) -> str | None:
    roles = set(
        UserRole.objects.filter(
            user=user,
            role__is_active=True,
            role__code__in=SystemRoleCode.values,
        )
        .filter(Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now()))
        .values_list("role__code", flat=True)
    )
    if SystemRoleCode.CREATOR in roles:
        return SystemRoleCode.CREATOR.value
    if SystemRoleCode.CLIENT in roles:
        return SystemRoleCode.CLIENT.value
    return None


@transaction.atomic
def get_referral_code(user: User) -> str:
    user = User.objects.select_for_update(no_key=True).get(pk=user.pk)
    if user.referral_code:
        return user.referral_code
    for _ in range(5):
        code = uuid4().hex[:16].upper()
        try:
            with transaction.atomic():
                user.referral_code = code
                user.save(update_fields=["referral_code", "updated_at"])
        except IntegrityError:
            continue
        return code
    raise RuntimeError("Could not allocate a referral code.")


def record_referral(invitee: User, inviter: User) -> None:
    role = referral_role(inviter)
    rules = ReferralAudienceRule.objects.filter(
        role=role, enabled=True, reward_amount__gt=0
    )
    ReferralReward.objects.bulk_create(
        [
            ReferralReward(
                inviter=inviter,
                invitee=invitee,
                role=rule.role,
                invitee_role=rule.invitee_role,
                reward_amount=rule.reward_amount,
                milestone=rule.milestone,
                required_calls=rule.required_calls,
                minimum_call_seconds=rule.minimum_call_seconds,
            )
            for rule in rules
        ]
    )


@transaction.atomic
def activate_referral(invitee: User, invitee_role: str) -> None:
    # Onboarding already holds the invitee's row lock.
    offers = ReferralReward.objects.filter(invitee=invitee, activated_at__isnull=True)
    selected = offers.filter(invitee_role=invitee_role).first()
    if selected is not None:
        selected.activated_at = timezone.now()
        selected.save(update_fields=["activated_at"])
    offers.delete()
    settle_referrals([invitee.pk], ReferralMilestone.SIGNUP)
    settle_referrals([invitee.pk], ReferralMilestone.ONBOARDING)


def settle_call_referrals(call: CallSession) -> None:
    if call.call_status != CallStatus.ENDED or call.call_mode != CallMode.ONE_TO_ONE:
        return
    ids = [call.caller.pk]
    if call.receiver is not None:
        ids.append(call.receiver.pk)
    settle_referrals(ids, ReferralMilestone.CALLS)


@transaction.atomic
def settle_referrals(invitee_ids: list[UUID], milestone: ReferralMilestone) -> None:
    candidates = ReferralReward.objects.filter(
        invitee_id__in=invitee_ids,
        milestone=milestone,
        activated_at__isnull=False,
        paid_at__isnull=True,
    ).order_by("inviter_id", "pk")
    for referral in candidates.select_for_update(of=("self",)).select_related(
        "invitee"
    ):
        if not referral.invitee.is_active:
            continue
        progress, target = _progress(referral)
        if progress >= target:
            inviter = User.objects.select_for_update(no_key=True).get(
                pk=referral.inviter.pk
            )
            if inviter.is_active:
                _credit(referral, inviter)
                referral.paid_at = timezone.now()
        referral.progress = progress
        referral.save(update_fields=["progress", "paid_at"])


def _progress(referral: ReferralReward) -> tuple[int, int]:
    started_at = referral.activated_at or referral.created_at
    if referral.milestone == ReferralMilestone.CALLS:
        count = CallSession.objects.filter(
            Q(caller=referral.invitee) | Q(receiver=referral.invitee),
            call_status=CallStatus.ENDED,
            call_mode=CallMode.ONE_TO_ONE,
            answered_at__gte=started_at,
            duration_seconds__gte=referral.minimum_call_seconds,
        ).count()
        return min(count, referral.required_calls), referral.required_calls
    if referral.milestone == ReferralMilestone.PURCHASE:
        purchased = PaymentOrder.objects.filter(
            user=referral.invitee,
            status=PaymentOrderStatus.PAID,
            fulfilled_at__gte=started_at,
        ).exists()
        return int(purchased), 1
    if referral.milestone == ReferralMilestone.ONBOARDING:
        return int(referral.invitee.onboarding_complete), 1
    return 1, 1


def _credit(referral: ReferralReward, inviter: User) -> None:
    if referral.role == SystemRoleCode.CREATOR:
        CreatorEarningsTransaction.objects.create(
            creator=inviter,
            amount_paise=referral.reward_amount,
            description="Referral reward",
        )
        return

    wallet, _ = Wallet.objects.get_or_create(user=inviter)
    wallet = Wallet.objects.select_for_update().get(pk=wallet.pk)
    wallet.balance += referral.reward_amount
    wallet.save(update_fields=["balance", "updated_at"])
    WalletTransaction.objects.create(
        wallet=wallet,
        transaction_type=WalletTransactionType.REWARD,
        amount=referral.reward_amount,
        balance_after=wallet.balance,
        description="Referral reward",
        reference_id=referral.pk,
    )
