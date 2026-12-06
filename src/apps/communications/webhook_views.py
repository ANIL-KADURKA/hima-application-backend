import json
import logging
from collections.abc import Sequence

from django.conf import settings
from drf_spectacular.utils import extend_schema
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.communications.services.impl.daily_webhook_service import (
    DailyWebhookService,
    verify_daily_signature,
)

logger = logging.getLogger("apps.api")


class DailyWebhookView(APIView):
    authentication_classes: Sequence[type[BaseAuthentication]] = ()
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "daily_webhook"

    @extend_schema(
        summary="Receive a signed Daily webhook",
        request=None,
        responses={200: None},
        tags=["communications"],
    )
    def post(self, request: Request) -> Response:
        body = request.body
        if len(body) > 1_000_000:
            raise ValidationError("Daily webhook payload is too large.")
        try:
            payload = json.loads(body)
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise ValidationError("Daily webhook payload must be valid JSON.") from exc
        if not isinstance(payload, dict) or not all(
            isinstance(key, str) for key in payload
        ):
            raise ValidationError("Daily webhook payload must be a JSON object.")

        signature = request.headers.get("X-Webhook-Signature", "")
        timestamp = request.headers.get("X-Webhook-Timestamp", "")
        if not signature or not timestamp:
            raise AuthenticationFailed("Daily webhook signature is missing.")
        verify_daily_signature(
            payload=payload,
            signature=signature,
            timestamp=timestamp,
            secret=settings.DAILY_WEBHOOK_HMAC_SECRET,
        )
        DailyWebhookService().receive(payload)
        logger.info(
            "Daily webhook accepted event_type=%s",
            payload.get("type", "test"),
        )
        return Response({"received": True})
