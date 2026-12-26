import uuid

from django.conf import settings
from django.db import models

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
            )
        ]


class PurchaseStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    COMPLETED = "completed", "Completed"
    FAILED = "failed", "Failed"
    REFUNDED = "refunded", "Refunded"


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
            )
        ]

    def __str__(self) -> str:
        return f"{self.transaction_type}:{self.amount}"
