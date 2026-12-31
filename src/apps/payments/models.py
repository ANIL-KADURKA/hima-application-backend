import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.core.models import TimestampedModel


class Wallet(TimestampedModel):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="wallet"
    )
    balance = models.PositiveBigIntegerField(default=0)

    class Meta(TimestampedModel.Meta):
        abstract = False
        db_table = "wallets"


class CoinPackage(TimestampedModel):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    code = models.CharField(max_length=40, unique=True)
    name = models.CharField(max_length=80)
    base_coins = models.PositiveIntegerField()
    bonus_coins = models.PositiveIntegerField(default=0)
    price_inr = models.DecimalField(max_digits=10, decimal_places=2)
    is_active = models.BooleanField(default=True)
    is_popular = models.BooleanField(default=False)
    display_order = models.PositiveSmallIntegerField(default=0)

    @property
    def total_coins(self) -> int:
        return self.base_coins + self.bonus_coins

    class Meta(TimestampedModel.Meta):
        abstract = False
        db_table = "coin_packages"
        ordering = ["display_order", "price_inr", "id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(base_coins__gt=0, price_inr__gt=0),
                name="coin_package_positive_values",
            ),
            models.UniqueConstraint(
                fields=["is_popular"],
                condition=models.Q(is_popular=True),
                name="single_popular_coin_package",
            ),
        ]


class PurchaseStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    COMPLETED = "completed", "Completed"
    FAILED = "failed", "Failed"
    REFUNDED = "refunded", "Refunded"


class PaymentOrderStatus(models.TextChoices):
    CREATED = "created", "Created"
    PENDING = "pending", "Pending"
    PAID = "paid", "Paid"
    FAILED = "failed", "Failed"
    CANCELLED = "cancelled", "Cancelled"
    EXPIRED = "expired", "Expired"
    REFUNDED = "refunded", "Refunded"


class PaymentOrder(TimestampedModel):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="payment_orders",
    )
    package = models.ForeignKey(
        CoinPackage,
        on_delete=models.SET_NULL,
        null=True,
        related_name="payment_orders",
    )
    package_code = models.CharField(max_length=40)
    package_name = models.CharField(max_length=80)
    coins = models.PositiveIntegerField()
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    currency = models.CharField(max_length=3, default="INR")
    status = models.CharField(
        max_length=20,
        choices=PaymentOrderStatus.choices,
        default=PaymentOrderStatus.CREATED,
    )
    provider = models.CharField(max_length=40, blank=True)
    provider_order_id = models.CharField(max_length=100, blank=True)
    payment_session_id = models.TextField(blank=True)
    idempotency_key = models.UUIDField()
    expires_at = models.DateTimeField(null=True, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    fulfilled_at = models.DateTimeField(null=True, blank=True)

    class Meta(TimestampedModel.Meta):
        abstract = False
        db_table = "payment_orders"
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "idempotency_key"],
                name="payment_order_user_idempotency_unique",
            ),
            models.UniqueConstraint(
                fields=["provider", "provider_order_id"],
                condition=~Q(provider_order_id=""),
                name="payment_order_provider_reference_unique",
            ),
            models.CheckConstraint(
                condition=Q(coins__gt=0, amount__gt=0),
                name="payment_order_positive_values",
            ),
        ]


class CoinPurchase(TimestampedModel):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="coin_purchases",
    )
    package = models.ForeignKey(
        CoinPackage, on_delete=models.SET_NULL, null=True, related_name="purchases"
    )
    order = models.OneToOneField(
        PaymentOrder,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="purchase",
    )
    package_name = models.CharField(max_length=80)
    coins = models.PositiveIntegerField()
    amount_inr = models.DecimalField(max_digits=10, decimal_places=2)
    status = models.CharField(
        max_length=20, choices=PurchaseStatus.choices, default=PurchaseStatus.PENDING
    )
    provider = models.CharField(max_length=40, blank=True)
    provider_reference = models.CharField(max_length=255, blank=True)

    class Meta(TimestampedModel.Meta):
        abstract = False
        db_table = "coin_purchases"
        ordering = ["-created_at", "-id"]


class PaymentAttemptStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    SUCCESS = "success", "Success"
    FAILED = "failed", "Failed"
    CANCELLED = "cancelled", "Cancelled"
    USER_DROPPED = "user_dropped", "User dropped"


class PaymentAttempt(TimestampedModel):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    order = models.ForeignKey(
        PaymentOrder, on_delete=models.PROTECT, related_name="attempts"
    )
    provider_payment_id = models.CharField(max_length=100, blank=True)
    status = models.CharField(
        max_length=20,
        choices=PaymentAttemptStatus.choices,
        default=PaymentAttemptStatus.PENDING,
    )
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    currency = models.CharField(max_length=3, default="INR")
    payment_method = models.CharField(max_length=40, blank=True)
    bank_reference = models.CharField(max_length=100, blank=True)
    failure_code = models.CharField(max_length=100, blank=True)
    failure_message = models.CharField(max_length=255, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)

    class Meta(TimestampedModel.Meta):
        abstract = False
        db_table = "payment_attempts"
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gt=0), name="payment_attempt_positive_amount"
            ),
            models.UniqueConstraint(
                fields=["provider_payment_id"],
                condition=~Q(provider_payment_id=""),
                name="payment_attempt_provider_id_unique",
            ),
        ]


class WebhookProcessingStatus(models.TextChoices):
    RECEIVED = "received", "Received"
    PROCESSED = "processed", "Processed"
    IGNORED = "ignored", "Ignored"
    FAILED = "failed", "Failed"


class PaymentWebhookEvent(TimestampedModel):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    provider = models.CharField(max_length=40)
    event_key = models.CharField(max_length=128)
    event_type = models.CharField(max_length=100, blank=True)
    provider_order_id = models.CharField(max_length=100, blank=True)
    provider_payment_id = models.CharField(max_length=100, blank=True)
    signature_verified = models.BooleanField(default=False)
    status = models.CharField(
        max_length=20,
        choices=WebhookProcessingStatus.choices,
        default=WebhookProcessingStatus.RECEIVED,
    )
    payload = models.JSONField(default=dict)
    error_message = models.CharField(max_length=255, blank=True)
    processed_at = models.DateTimeField(null=True, blank=True)

    class Meta(TimestampedModel.Meta):
        abstract = False
        db_table = "payment_webhook_events"
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["provider", "event_key"],
                name="payment_webhook_provider_event_unique",
            )
        ]


class RefundStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    SUCCESS = "success", "Success"
    FAILED = "failed", "Failed"
    CANCELLED = "cancelled", "Cancelled"


class PaymentRefund(TimestampedModel):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    order = models.ForeignKey(
        PaymentOrder, on_delete=models.PROTECT, related_name="refunds"
    )
    attempt = models.ForeignKey(
        PaymentAttempt,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="refunds",
    )
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    currency = models.CharField(max_length=3, default="INR")
    status = models.CharField(
        max_length=20, choices=RefundStatus.choices, default=RefundStatus.PENDING
    )
    reason = models.CharField(max_length=255, blank=True)
    provider_refund_id = models.CharField(max_length=100, blank=True)
    idempotency_key = models.UUIDField(unique=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta(TimestampedModel.Meta):
        abstract = False
        db_table = "payment_refunds"
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gt=0), name="payment_refund_positive_amount"
            ),
            models.UniqueConstraint(
                fields=["provider_refund_id"],
                condition=~Q(provider_refund_id=""),
                name="payment_refund_provider_id_unique",
            ),
        ]


class WalletTransactionType(models.TextChoices):
    PURCHASE = "purchase", "Purchase"
    CALL_CHARGE = "call_charge", "Call charge"
    REFUND = "refund", "Refund"
    REWARD = "reward", "Reward"
    ADJUSTMENT = "adjustment", "Adjustment"


class WalletTransaction(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    wallet = models.ForeignKey(
        Wallet, on_delete=models.CASCADE, related_name="transactions"
    )
    transaction_type = models.CharField(
        max_length=30, choices=WalletTransactionType.choices
    )
    amount = models.BigIntegerField()
    balance_after = models.PositiveBigIntegerField()
    description = models.CharField(max_length=255)
    reference_id = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "wallet_transactions"
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=~models.Q(amount=0), name="wallet_transaction_nonzero_amount"
            ),
            models.UniqueConstraint(
                fields=["wallet", "transaction_type", "reference_id"],
                condition=Q(reference_id__isnull=False),
                name="wallet_transaction_reference_unique",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.transaction_type}:{self.amount}"


class CreatorEarningsTransaction(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    creator = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="earnings_transactions",
    )
    amount_paise = models.BigIntegerField()
    description = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "creator_earnings_transactions"
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["creator", "-created_at"])]
        constraints = [
            models.CheckConstraint(
                condition=~Q(amount_paise=0),
                name="creator_earnings_amount_nonzero",
            ),
        ]

    def __str__(self) -> str:
        return self.description


class ReferralMilestone(models.TextChoices):
    SIGNUP = "signup", "Verified account creation"
    ONBOARDING = "onboarding", "Complete onboarding"
    CALLS = "calls", "Complete calls"
    PURCHASE = "purchase", "Complete a coin purchase"


class ReferralAudienceRule(models.Model):
    role = models.CharField(max_length=7)
    invitee_role = models.CharField(max_length=7)
    enabled = models.BooleanField(default=False)
    reward_amount = models.PositiveIntegerField(default=0)
    milestone = models.CharField(
        max_length=12,
        choices=ReferralMilestone.choices,
        default=ReferralMilestone.SIGNUP,
    )
    required_calls = models.PositiveSmallIntegerField(default=1)
    minimum_call_seconds = models.PositiveIntegerField(default=60)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["role", "invitee_role"], name="unique_referral_audience"
            ),
            models.CheckConstraint(
                condition=~Q(invitee_role="CREATOR", milestone="purchase"),
                name="referral_creator_no_coin_purchase",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.role} to {self.invitee_role}"


class ReferralReward(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    inviter = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="referral_rewards",
    )
    invitee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="received_referral_rewards",
    )
    role = models.CharField(max_length=7)
    invitee_role = models.CharField(max_length=7, blank=True, default="")
    reward_amount = models.PositiveIntegerField()
    milestone = models.CharField(max_length=12, choices=ReferralMilestone.choices)
    required_calls = models.PositiveSmallIntegerField()
    minimum_call_seconds = models.PositiveIntegerField()
    progress = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    activated_at = models.DateTimeField(null=True, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        indexes = [models.Index(fields=["inviter", "role", "-created_at"])]
        constraints = [
            models.UniqueConstraint(
                fields=["invitee", "invitee_role"], name="unique_referral_offer"
            ),
            models.UniqueConstraint(
                fields=["invitee"],
                condition=Q(activated_at__isnull=False),
                name="unique_active_invitee_reward",
            ),
        ]

    def __str__(self) -> str:
        return str(self.pk)
