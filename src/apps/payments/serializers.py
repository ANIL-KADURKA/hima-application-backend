from rest_framework import serializers

from apps.payments.models import CoinPackage, CoinPurchase, WalletTransaction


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
        ]


class CoinPurchaseSerializer(serializers.ModelSerializer[CoinPurchase]):
    class Meta:  # pyright: ignore[reportIncompatibleVariableOverride]
        model = CoinPurchase
        fields = ["id", "package_name", "coins", "amount_inr", "status", "created_at"]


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


class CallQuoteSerializer(serializers.Serializer[dict[str, object]]):
    call_type = serializers.ChoiceField(choices=["audio", "video"])
    balance = serializers.IntegerField(min_value=0)
    coins_per_minute = serializers.IntegerField(min_value=1)
    is_sufficient = serializers.BooleanField()
    available_minutes = serializers.IntegerField(min_value=0)
