from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import AuthenticationFailed, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.authentication.authentication import SessionTokenAuthentication
from apps.communications.models import CallPricing
from apps.payments.models import CoinPackage, CoinPurchase, Wallet, WalletTransaction
from apps.payments.serializers import (
    CallQuoteSerializer,
    CoinPackageSerializer,
    CoinPurchaseSerializer,
    WalletSummarySerializer,
    WalletTransactionSerializer,
)
from apps.users.models import User


def _user(request: Request) -> User:
    if not isinstance(request.user, User):
        raise AuthenticationFailed("Authentication is required.")
    return request.user


def _wallet(user: User) -> Wallet:
    wallet, _ = Wallet.objects.get_or_create(user=user)
    return wallet


class WalletSummaryView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=WalletSummarySerializer, tags=["payments"])
    def get(self, request: Request) -> Response:
        return Response(
            WalletSummarySerializer({"balance": _wallet(_user(request)).balance}).data
        )


class CoinPackagesView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=CoinPackageSerializer(many=True), tags=["payments"])
    def get(self, request: Request) -> Response:
        del request
        packages = CoinPackage.objects.filter(is_active=True)
        return Response(CoinPackageSerializer(packages, many=True).data)


class PurchaseHistoryView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=CoinPurchaseSerializer(many=True), tags=["payments"])
    def get(self, request: Request) -> Response:
        purchases = CoinPurchase.objects.filter(user=_user(request))[:100]
        return Response(CoinPurchaseSerializer(purchases, many=True).data)


class WalletTransactionsView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=WalletTransactionSerializer(many=True), tags=["payments"])
    def get(self, request: Request) -> Response:
        transactions = WalletTransaction.objects.filter(wallet=_wallet(_user(request)))[
            :100
        ]
        return Response(WalletTransactionSerializer(transactions, many=True).data)


class CallQuoteView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=CallQuoteSerializer, tags=["payments"])
    def get(self, request: Request) -> Response:
        call_type = request.query_params.get("call_type")
        if call_type not in {"audio", "video"}:
            raise ValidationError({"call_type": "Choose audio or video."})
        pricing = CallPricing.objects.filter(pk=1).first() or CallPricing()
        rate = int(
            pricing.audio_coins_per_minute
            if call_type == "audio"
            else pricing.video_coins_per_minute
        )
        balance = int(_wallet(_user(request)).balance)
        payload: dict[str, object] = {
            "call_type": call_type,
            "balance": balance,
            "coins_per_minute": rate,
            "is_sufficient": balance >= rate,
            "available_minutes": balance // rate,
        }
        return Response(CallQuoteSerializer(payload).data)
