import logging
from decimal import Decimal

from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.authentication.authentication import SessionTokenAuthentication
from apps.communications.models import CallPricing
from apps.users.permissions import IsAdminUser

logger = logging.getLogger("apps.api")


class CallPricingSerializer(serializers.Serializer[CallPricing]):
    coin_value_inr = serializers.DecimalField(
        max_digits=10, decimal_places=2, min_value=Decimal("0.01")
    )
    audio_coins_per_minute = serializers.IntegerField(min_value=1, max_value=2147483647)
    video_coins_per_minute = serializers.IntegerField(min_value=1, max_value=2147483647)
    creator_share_percent = serializers.DecimalField(
        max_digits=5,
        decimal_places=2,
        min_value=Decimal("0"),
        max_value=Decimal("100"),
    )
    platform_share_percent = serializers.DecimalField(
        max_digits=5, decimal_places=2, read_only=True
    )
    minimum_withdrawal_inr = serializers.DecimalField(
        max_digits=12, decimal_places=2, min_value=Decimal("0.01")
    )


class AdminCallPricingView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated, IsAdminUser]

    @extend_schema(responses=CallPricingSerializer, tags=["admin"])
    def get(self, request: Request) -> Response:
        pricing = CallPricing.objects.filter(pk=1).first() or CallPricing()
        return Response(CallPricingSerializer(pricing).data)

    @extend_schema(
        request=CallPricingSerializer, responses=CallPricingSerializer, tags=["admin"]
    )
    def put(self, request: Request) -> Response:
        serializer = CallPricingSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        pricing, _ = CallPricing.objects.update_or_create(
            pk=1, defaults=serializer.validated_data
        )
        logger.info("Admin updated call pricing actor_id=%s", request.user.pk)
        return Response(CallPricingSerializer(pricing).data)
