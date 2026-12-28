from typing import cast
from uuid import UUID

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import (
    APIException,
    AuthenticationFailed,
    NotFound,
    PermissionDenied,
    ValidationError,
)
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.authentication.authentication import SessionTokenAuthentication
from apps.communications.models import CallPricing
from apps.payments.cashfree import (
    CashfreeApiError,
    CashfreeClient,
    CashfreeConfigurationError,
)
from apps.payments.models import (
    CoinPackage,
    CoinPurchase,
    CreatorEarningsTransaction,
    PaymentOrder,
    Wallet,
    WalletTransaction,
)
from apps.payments.serializers import (
    AdminCoinPackageSerializer,
    AdminPaymentOrderSerializer,
    CallQuoteSerializer,
    CoinPackageSerializer,
    CoinPurchaseSerializer,
    CreatePaymentOrderSerializer,
    CreatorEarningsSerializer,
    PaymentOrderSerializer,
    PaymentOrderStatusSerializer,
    WalletSummarySerializer,
    WalletTransactionSerializer,
)
from apps.payments.services import (
    PaymentConflictError,
    attach_payment_session,
    create_payment_order,
)
from apps.users.models import SystemRoleCode, User, UserRole
from apps.users.permissions import IsAdminUser


def _user(request: Request) -> User:
    if not isinstance(request.user, User):
        raise AuthenticationFailed("Authentication is required.")
    return request.user


def _wallet(user: User) -> Wallet:
    wallet, _ = Wallet.objects.get_or_create(user=user)
    return wallet


def _validate_package_visibility(values: dict[str, object]) -> None:
    if values.get("is_popular") and not values.get("is_active", True):
        raise ValidationError(
            {"is_popular": "Only an active package can be marked as most popular."}
        )


class Conflict(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_code = "conflict"


class PaymentGatewayUnavailable(APIException):
    status_code = status.HTTP_502_BAD_GATEWAY
    default_code = "payment_gateway_unavailable"
    default_detail = "The payment gateway is temporarily unavailable."


class WalletSummaryView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=WalletSummarySerializer, tags=["payments"])
    def get(self, request: Request) -> Response:
        return Response(
            WalletSummarySerializer({"balance": _wallet(_user(request)).balance}).data
        )


class CreatorEarningsView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=CreatorEarningsSerializer, tags=["payments"])
    def get(self, request: Request) -> Response:
        creator = _user(request)
        if (
            not UserRole.objects.filter(
                user=creator,
                role__code=SystemRoleCode.CREATOR,
                role__is_active=True,
            )
            .filter(Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now()))
            .exists()
        ):
            raise PermissionDenied("Earnings are available to creators only.")

        transactions = list(CreatorEarningsTransaction.objects.filter(creator=creator))
        pricing = CallPricing.objects.filter(pk=1).first() or CallPricing()
        return Response(
            CreatorEarningsSerializer(
                {
                    "balance_paise": sum(entry.amount_paise for entry in transactions),
                    "minimum_withdrawal_paise": int(
                        pricing.minimum_withdrawal_inr * 100
                    ),
                    "transactions": transactions,
                }
            ).data
        )


class CoinPackagesView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=CoinPackageSerializer(many=True), tags=["payments"])
    def get(self, request: Request) -> Response:
        del request
        packages = CoinPackage.objects.filter(is_active=True)
        return Response(CoinPackageSerializer(packages, many=True).data)


class AdminCoinPackagesView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated, IsAdminUser]

    @extend_schema(
        responses=AdminCoinPackageSerializer(many=True), tags=["admin-payments"]
    )
    def get(self, request: Request) -> Response:
        del request
        packages = CoinPackage.objects.all()
        return Response(AdminCoinPackageSerializer(packages, many=True).data)

    @extend_schema(
        request=AdminCoinPackageSerializer,
        responses=AdminCoinPackageSerializer,
        tags=["admin-payments"],
    )
    def post(self, request: Request) -> Response:
        serializer = AdminCoinPackageSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        _validate_package_visibility(serializer.validated_data)
        with transaction.atomic():
            if serializer.validated_data.get("is_popular"):
                CoinPackage.objects.filter(is_popular=True).update(is_popular=False)
            package = serializer.save()
        return Response(AdminCoinPackageSerializer(package).data, status=201)


class AdminCoinPackageDetailView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated, IsAdminUser]

    @staticmethod
    def _get_package(package_id: UUID) -> CoinPackage:
        package = CoinPackage.objects.filter(pk=package_id).first()
        if package is None:
            raise NotFound("Coin package not found.")
        return package

    @extend_schema(responses=AdminCoinPackageSerializer, tags=["admin-payments"])
    def get(self, request: Request, package_id: UUID) -> Response:
        del request
        return Response(AdminCoinPackageSerializer(self._get_package(package_id)).data)

    @extend_schema(
        request=AdminCoinPackageSerializer,
        responses=AdminCoinPackageSerializer,
        tags=["admin-payments"],
    )
    def patch(self, request: Request, package_id: UUID) -> Response:
        package = self._get_package(package_id)
        serializer = AdminCoinPackageSerializer(
            package, data=request.data, partial=True
        )
        serializer.is_valid(raise_exception=True)
        next_values: dict[str, object] = {
            "is_active": serializer.validated_data.get("is_active", package.is_active),
            "is_popular": serializer.validated_data.get(
                "is_popular", package.is_popular
            ),
        }
        _validate_package_visibility(next_values)
        with transaction.atomic():
            if next_values["is_popular"]:
                CoinPackage.objects.filter(is_popular=True).exclude(
                    pk=package.pk
                ).update(is_popular=False)
            package = serializer.save()
        return Response(AdminCoinPackageSerializer(package).data)

    @extend_schema(responses={204: None}, tags=["admin-payments"])
    def delete(self, request: Request, package_id: UUID) -> Response:
        del request
        self._get_package(package_id).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class PaymentOrdersView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=PaymentOrderSerializer(many=True), tags=["payments"])
    def get(self, request: Request) -> Response:
        orders = PaymentOrder.objects.filter(user=_user(request))[:100]
        return Response(PaymentOrderSerializer(orders, many=True).data)

    @extend_schema(
        request=CreatePaymentOrderSerializer,
        responses={201: PaymentOrderSerializer, 200: PaymentOrderSerializer},
        tags=["payments"],
    )
    def post(self, request: Request) -> Response:
        serializer = CreatePaymentOrderSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        package_id = cast("UUID", serializer.validated_data["package_id"])
        idempotency_key = cast("UUID", serializer.validated_data["idempotency_key"])
        package = CoinPackage.objects.filter(pk=package_id, is_active=True).first()
        if package is None:
            raise ValidationError({"package_id": "Choose an active coin package."})
        try:
            order, created = create_payment_order(
                user=_user(request),
                package=package,
                idempotency_key=idempotency_key,
            )
        except PaymentConflictError as exc:
            raise Conflict(str(exc)) from exc
        if not order.payment_session_id:
            try:
                cashfree_order = CashfreeClient().create_order(order, _user(request))
            except CashfreeConfigurationError as exc:
                raise ValidationError({"payment": str(exc)}) from exc
            except CashfreeApiError as exc:
                raise PaymentGatewayUnavailable() from exc
            order = attach_payment_session(
                order_id=order.id,
                provider="cashfree",
                provider_order_id=cashfree_order.provider_order_id,
                payment_session_id=cashfree_order.payment_session_id,
            )
        response_status = status.HTTP_201_CREATED if created else status.HTTP_200_OK
        return Response(PaymentOrderSerializer(order).data, status=response_status)


class PaymentOrderDetailView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=PaymentOrderSerializer, tags=["payments"])
    def get(self, request: Request, order_id: UUID) -> Response:
        order = PaymentOrder.objects.filter(pk=order_id, user=_user(request)).first()
        if order is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        return Response(PaymentOrderSerializer(order).data)


class PaymentOrderStatusView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=PaymentOrderStatusSerializer, tags=["payments"])
    def get(self, request: Request, order_id: UUID) -> Response:
        order = PaymentOrder.objects.filter(pk=order_id, user=_user(request)).first()
        if order is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        return Response(PaymentOrderStatusSerializer(order).data)


class AdminPaymentOrdersView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated, IsAdminUser]

    @extend_schema(
        responses=AdminPaymentOrderSerializer(many=True), tags=["admin-payments"]
    )
    def get(self, request: Request) -> Response:
        del request
        orders = PaymentOrder.objects.select_related("user").prefetch_related(
            "attempts", "refunds"
        )[:200]
        return Response(AdminPaymentOrderSerializer(orders, many=True).data)


class AdminPaymentOrderDetailView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated, IsAdminUser]

    @extend_schema(responses=AdminPaymentOrderSerializer, tags=["admin-payments"])
    def get(self, request: Request, order_id: UUID) -> Response:
        del request
        order = (
            PaymentOrder.objects.select_related("user")
            .prefetch_related("attempts", "refunds")
            .filter(pk=order_id)
            .first()
        )
        if order is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        return Response(AdminPaymentOrderSerializer(order).data)


class PurchaseHistoryView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=CoinPurchaseSerializer(many=True), tags=["payments"])
    def get(self, request: Request) -> Response:
        purchases = (
            CoinPurchase.objects.filter(user=_user(request))
            .select_related("user", "order")
            .prefetch_related("order__attempts")[:100]
        )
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
