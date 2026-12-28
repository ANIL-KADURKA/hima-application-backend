from datetime import datetime

from django.conf import settings
from rest_framework import serializers

from apps.payments.models import (
    CoinPackage,
    CoinPurchase,
    CreatorEarningsTransaction,
    PaymentAttempt,
    PaymentOrder,
    PaymentRefund,
    WalletTransaction,
)


class CoinPackageSerializer(serializers.ModelSerializer[CoinPackage]):
    total_coins = serializers.IntegerField(read_only=True)

    class Meta:  # pyright: ignore[reportIncompatibleVariableOverride]
        model = CoinPackage
        fields = [
            "id",
            "code",
            "name",
            "base_coins",
            "bonus_coins",
            "total_coins",
            "price_inr",
            "is_popular",
        ]


class AdminCoinPackageSerializer(serializers.ModelSerializer[CoinPackage]):
    total_coins = serializers.IntegerField(read_only=True)

    class Meta:  # pyright: ignore[reportIncompatibleVariableOverride]
        model = CoinPackage
        fields = [
            "id",
            "code",
            "name",
            "base_coins",
            "bonus_coins",
            "total_coins",
            "price_inr",
            "is_active",
            "is_popular",
            "display_order",
        ]


class CoinPurchaseSerializer(serializers.ModelSerializer[CoinPurchase]):
    receipt_number = serializers.SerializerMethodField()
    currency = serializers.SerializerMethodField()
    paid_at = serializers.SerializerMethodField()
    payment_method = serializers.SerializerMethodField()
    bank_reference = serializers.SerializerMethodField()
    customer_name = serializers.CharField(source="user.full_name", read_only=True)
    customer_email = serializers.EmailField(source="user.email", read_only=True)
    customer_phone = serializers.CharField(source="user.phone_number", read_only=True)

    def _successful_attempt(self, obj: CoinPurchase) -> PaymentAttempt | None:
        if obj.order is None:
            return None
        return next(
            (
                attempt
                for attempt in obj.order.attempts.all()
                if attempt.status == "success"
            ),
            None,
        )

    def get_receipt_number(self, obj: CoinPurchase) -> str:
        if obj.order and obj.order.provider_order_id:
            provider_id = obj.order.provider_order_id
            if provider_id == f"hima_{obj.order.id.hex}":
                return f"kanya_{obj.order.id.hex}"
            return provider_id
        return f"KANYA-{str(obj.id).split('-')[0].upper()}"

    def get_currency(self, obj: CoinPurchase) -> str:
        return obj.order.currency if obj.order else "INR"

    def get_paid_at(self, obj: CoinPurchase) -> datetime | None:
        return obj.order.paid_at if obj.order else None

    def get_payment_method(self, obj: CoinPurchase) -> str:
        attempt = self._successful_attempt(obj)
        return attempt.payment_method if attempt else ""

    def get_bank_reference(self, obj: CoinPurchase) -> str:
        attempt = self._successful_attempt(obj)
        return attempt.bank_reference if attempt else ""

    class Meta:  # pyright: ignore[reportIncompatibleVariableOverride]
        model = CoinPurchase
        fields = [
            "id",
            "order",
            "package_name",
            "coins",
            "amount_inr",
            "status",
            "provider",
            "provider_reference",
            "receipt_number",
            "currency",
            "paid_at",
            "payment_method",
            "bank_reference",
            "customer_name",
            "customer_email",
            "customer_phone",
            "created_at",
        ]


class CreatePaymentOrderSerializer(serializers.Serializer[dict[str, object]]):
    package_id = serializers.UUIDField()
    idempotency_key = serializers.UUIDField()


class PaymentOrderSerializer(serializers.ModelSerializer[PaymentOrder]):
    payment_environment = serializers.SerializerMethodField()

    def get_payment_environment(self, obj: PaymentOrder) -> str:
        del obj
        return str(settings.CASHFREE_ENV)

    class Meta:  # pyright: ignore[reportIncompatibleVariableOverride]
        model = PaymentOrder
        fields = [
            "id",
            "package_code",
            "package_name",
            "coins",
            "amount",
            "currency",
            "status",
            "provider",
            "provider_order_id",
            "payment_session_id",
            "payment_environment",
            "expires_at",
            "paid_at",
            "fulfilled_at",
            "created_at",
            "updated_at",
        ]


class PaymentOrderStatusSerializer(serializers.ModelSerializer[PaymentOrder]):
    class Meta:  # pyright: ignore[reportIncompatibleVariableOverride]
        model = PaymentOrder
        fields = ["id", "status", "paid_at", "fulfilled_at", "updated_at"]


class PaymentAttemptSerializer(serializers.ModelSerializer[PaymentAttempt]):
    class Meta:  # pyright: ignore[reportIncompatibleVariableOverride]
        model = PaymentAttempt
        fields = [
            "id",
            "provider_payment_id",
            "status",
            "amount",
            "currency",
            "payment_method",
            "bank_reference",
            "failure_code",
            "failure_message",
            "paid_at",
            "created_at",
        ]


class PaymentRefundSerializer(serializers.ModelSerializer[PaymentRefund]):
    class Meta:  # pyright: ignore[reportIncompatibleVariableOverride]
        model = PaymentRefund
        fields = [
            "id",
            "amount",
            "currency",
            "status",
            "reason",
            "provider_refund_id",
            "completed_at",
            "created_at",
        ]


class AdminPaymentOrderSerializer(PaymentOrderSerializer):
    attempts = PaymentAttemptSerializer(many=True, read_only=True)
    refunds = PaymentRefundSerializer(many=True, read_only=True)

    class Meta(PaymentOrderSerializer.Meta):
        fields = [
            "id",
            "user",
            "package_code",
            "package_name",
            "coins",
            "amount",
            "currency",
            "status",
            "provider",
            "provider_order_id",
            "expires_at",
            "paid_at",
            "fulfilled_at",
            "attempts",
            "refunds",
            "created_at",
            "updated_at",
        ]


class WalletTransactionSerializer(serializers.ModelSerializer[WalletTransaction]):
    class Meta:  # pyright: ignore[reportIncompatibleVariableOverride]
        model = WalletTransaction
        fields = [
            "id",
            "transaction_type",
            "amount",
            "balance_after",
            "description",
            "created_at",
        ]


class WalletSummarySerializer(serializers.Serializer[dict[str, object]]):
    balance = serializers.IntegerField(min_value=0)


class CreatorEarningsTransactionSerializer(
    serializers.ModelSerializer[CreatorEarningsTransaction]
):
    class Meta:  # pyright: ignore[reportIncompatibleVariableOverride]
        model = CreatorEarningsTransaction
        fields = ["id", "amount_paise", "description", "created_at"]
        read_only_fields = fields


class CreatorEarningsSerializer(serializers.Serializer[dict[str, object]]):
    balance_paise = serializers.IntegerField(read_only=True)
    minimum_withdrawal_paise = serializers.IntegerField(read_only=True)
    transactions = CreatorEarningsTransactionSerializer(many=True, read_only=True)


class CallQuoteSerializer(serializers.Serializer[dict[str, object]]):
    call_type = serializers.ChoiceField(choices=["audio", "video"])
    balance = serializers.IntegerField(min_value=0)
    coins_per_minute = serializers.IntegerField(min_value=1)
    is_sufficient = serializers.BooleanField()
    available_minutes = serializers.IntegerField(min_value=0)
