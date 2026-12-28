import hashlib
import json
from collections.abc import Sequence
from decimal import Decimal, InvalidOperation
from typing import TYPE_CHECKING, cast
from uuid import UUID

from django.utils import timezone
from django.utils.dateparse import parse_datetime
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import (
    APIException,
    AuthenticationFailed,
    ValidationError,
)
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.authentication.authentication import SessionTokenAuthentication
from apps.payments.cashfree import CashfreeApiError, CashfreeClient
from apps.payments.models import (
    PaymentOrder,
    PaymentOrderStatus,
    PaymentWebhookEvent,
    WebhookProcessingStatus,
)
from apps.payments.serializers import PaymentOrderStatusSerializer
from apps.payments.services import (
    PaymentConfirmation,
    PaymentVerificationError,
    fulfil_paid_order,
)
from apps.users.models import User

if TYPE_CHECKING:
    from datetime import datetime


class PaymentGatewayUnavailable(APIException):
    status_code = status.HTTP_502_BAD_GATEWAY
    default_code = "payment_gateway_unavailable"
    default_detail = "The payment gateway is temporarily unavailable."


def _user(request: Request) -> User:
    if not isinstance(request.user, User):
        raise AuthenticationFailed("Authentication is required.")
    return request.user


class CashfreeVerifyOrderView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=PaymentOrderStatusSerializer, tags=["payments"])
    def post(self, request: Request, order_id: UUID) -> Response:
        order = PaymentOrder.objects.filter(
            pk=order_id, user=_user(request), provider="cashfree"
        ).first()
        if order is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        if not order.provider_order_id:
            raise ValidationError({"order": "Payment checkout has not been created."})
        try:
            provider_order = CashfreeClient().get_order(order.provider_order_id)
            provider_status = provider_order.get("order_status")
            if provider_status == "PAID" and order.fulfilled_at is None:
                payment = _successful_payment(
                    CashfreeClient().get_payments(order.provider_order_id)
                )
                order = fulfil_paid_order(
                    order_id=order.id,
                    confirmation=_confirmation(payment),
                )
            elif provider_status in {"EXPIRED", "TERMINATED"}:
                order.status = (
                    PaymentOrderStatus.EXPIRED
                    if provider_status == "EXPIRED"
                    else PaymentOrderStatus.CANCELLED
                )
                order.save(update_fields=["status", "updated_at"])
        except (CashfreeApiError, PaymentVerificationError) as exc:
            raise PaymentGatewayUnavailable() from exc
        return Response(PaymentOrderStatusSerializer(order).data)


class CashfreeWebhookView(APIView):
    authentication_classes: Sequence[type[BaseAuthentication]] = ()
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "cashfree_webhook"

    @extend_schema(exclude=True)
    def post(self, request: Request) -> Response:
        raw_body = request.body
        signature = request.headers.get("X-Webhook-Signature", "")
        timestamp = request.headers.get("X-Webhook-Timestamp", "")
        client = CashfreeClient()
        if (
            not signature
            or not timestamp
            or not client.verify_webhook(raw_body, signature, timestamp)
        ):
            return Response(status=status.HTTP_400_BAD_REQUEST)
        try:
            payload = json.loads(raw_body)
        except json.JSONDecodeError:
            return Response(status=status.HTTP_400_BAD_REQUEST)
        if not isinstance(payload, dict):
            return Response(status=status.HTTP_400_BAD_REQUEST)

        event_key = hashlib.sha256(raw_body).hexdigest()
        event, _ = PaymentWebhookEvent.objects.get_or_create(
            provider="cashfree",
            event_key=event_key,
            defaults={
                "event_type": str(payload.get("type", "")),
                "signature_verified": True,
                "payload": payload,
            },
        )
        if event.status in {
            WebhookProcessingStatus.PROCESSED,
            WebhookProcessingStatus.IGNORED,
        }:
            return Response({"received": True})

        data = payload.get("data")
        order_data = data.get("order") if isinstance(data, dict) else None
        payment_data = data.get("payment") if isinstance(data, dict) else None
        provider_order_id = (
            str(order_data.get("order_id", "")) if isinstance(order_data, dict) else ""
        )
        order = PaymentOrder.objects.filter(
            provider="cashfree", provider_order_id=provider_order_id
        ).first()
        if order is None or not isinstance(payment_data, dict):
            _finish_event(event, WebhookProcessingStatus.IGNORED)
            return Response({"received": True})
        event.provider_order_id = provider_order_id
        event.provider_payment_id = str(payment_data.get("cf_payment_id", ""))
        event.save(
            update_fields=["provider_order_id", "provider_payment_id", "updated_at"]
        )
        try:
            if payment_data.get("payment_status") == "SUCCESS":
                fulfil_paid_order(
                    order_id=order.id,
                    confirmation=_confirmation(cast("dict[str, object]", payment_data)),
                )
            _finish_event(event, WebhookProcessingStatus.PROCESSED)
        except (InvalidOperation, PaymentVerificationError, ValueError) as exc:
            event.error_message = str(exc)[:255]
            _finish_event(event, WebhookProcessingStatus.FAILED)
            raise
        return Response({"received": True})


class CashfreeReturnView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(exclude=True)
    def get(self, request: Request) -> Response:
        return Response(
            {
                "message": "Payment received. You can return to KANYA.",
                "order_id": request.query_params.get("order_id"),
            }
        )


def _successful_payment(payments: list[dict[str, object]]) -> dict[str, object]:
    payment = next(
        (item for item in payments if item.get("payment_status") == "SUCCESS"), None
    )
    if payment is None:
        raise PaymentVerificationError("No successful payment was found for the order.")
    return payment


def _confirmation(payment: dict[str, object]) -> PaymentConfirmation:
    provider_payment_id = str(payment.get("cf_payment_id", ""))
    if not provider_payment_id:
        raise PaymentVerificationError("Cashfree payment ID is missing.")
    paid_at_value = payment.get("payment_completion_time") or payment.get(
        "payment_time"
    )
    paid_at: datetime | None = None
    if isinstance(paid_at_value, str):
        paid_at = parse_datetime(paid_at_value)
    return PaymentConfirmation(
        provider_payment_id=provider_payment_id,
        amount=Decimal(str(payment.get("payment_amount", ""))),
        currency=str(
            payment.get("payment_currency", payment.get("order_currency", ""))
        ),
        payment_method=str(payment.get("payment_group", "")),
        bank_reference=str(payment.get("bank_reference", "")),
        paid_at=paid_at,
    )


def _finish_event(event: PaymentWebhookEvent, status_value: str) -> None:
    event.status = status_value
    event.processed_at = timezone.now()
    event.save(update_fields=["status", "processed_at", "error_message", "updated_at"])
