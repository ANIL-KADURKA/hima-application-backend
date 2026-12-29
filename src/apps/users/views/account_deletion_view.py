from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import AuthenticationFailed, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.authentication.authentication import SessionTokenAuthentication
from apps.users.models import User
from apps.users.models.user_model import AccountDeletionReason
from apps.users.permissions import CanManageUsers, IsAdminUser
from apps.users.services.account_deletion import (
    cancel_account_deletion,
    get_deletion_status,
    request_account_deletion,
)

if TYPE_CHECKING:
    from uuid import UUID

    from rest_framework.request import Request


logger = logging.getLogger("apps.api")


class ConfirmedBalancesSerializer(serializers.Serializer[dict[str, int]]):
    coin_balance = serializers.IntegerField(min_value=0)
    earnings_balance_paise = serializers.IntegerField(min_value=0)


class DeletionSubmissionSerializer(serializers.Serializer[dict[str, object]]):
    reason = serializers.ChoiceField(choices=AccountDeletionReason.choices)
    confirm = serializers.BooleanField(required=True)
    reason_details = serializers.CharField(
        required=False, allow_blank=True, max_length=500
    )
    confirmed_balances = ConfirmedBalancesSerializer(required=False)

    def validate(self, attrs: dict[str, object]) -> dict[str, object]:
        details = str(attrs.get("reason_details", "")).strip()
        if attrs["reason"] == AccountDeletionReason.OTHER.value and len(details) < 20:
            raise serializers.ValidationError(
                {"reason_details": "Explain your reason in at least 20 characters."}
            )
        attrs["reason_details"] = (
            details if attrs["reason"] == AccountDeletionReason.OTHER.value else ""
        )
        return attrs


class DeletionStatusSerializer(serializers.Serializer[dict[str, object]]):
    status = serializers.ChoiceField(choices=["ready", "pending", "deleted"])
    coin_balance = serializers.IntegerField()
    earnings_balance_paise = serializers.IntegerField()
    payment_pending = serializers.BooleanField()
    settlement_required = serializers.BooleanField()
    requested_at = serializers.DateTimeField(allow_null=True)
    reason = serializers.ChoiceField(
        choices=AccountDeletionReason.choices, allow_blank=True
    )
    reason_details = serializers.CharField(allow_blank=True)


class AdminDeletionStatusSerializer(DeletionStatusSerializer):
    id = serializers.UUIDField()


class AccountDeletionView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated]

    @staticmethod
    def _user(request: Request) -> User:
        if not isinstance(request.user, User):
            raise AuthenticationFailed("Authentication is required.")
        return request.user

    @extend_schema(responses=DeletionStatusSerializer, tags=["users"])
    def get(self, request: Request) -> Response:
        state = get_deletion_status(self._user(request))
        return Response(DeletionStatusSerializer(state.payload()).data)

    @extend_schema(
        request=DeletionSubmissionSerializer,
        responses={200: DeletionStatusSerializer, 202: DeletionStatusSerializer},
        tags=["users"],
    )
    def post(self, request: Request) -> Response:
        submission = DeletionSubmissionSerializer(data=request.data)
        submission.is_valid(raise_exception=True)
        if not submission.validated_data["confirm"]:
            raise ValidationError(
                {"confirm": "Confirm that you want to delete your account."}
            )
        data = submission.validated_data
        balances = data.get("confirmed_balances")
        state = request_account_deletion(
            self._user(request).pk,
            str(data["reason"]),
            reason_details=str(data["reason_details"]),
            confirmed_balances=(
                balances["coin_balance"],
                balances["earnings_balance_paise"],
            )
            if balances is not None
            else None,
        )
        return Response(
            DeletionStatusSerializer(state.payload()).data,
            status=202 if state.status == "pending" else 200,
        )

    @extend_schema(responses={204: None}, tags=["users"])
    def delete(self, request: Request) -> Response:
        cancel_account_deletion(self._user(request).pk)
        return Response(status=204)


class AdminAccountDeletionListView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated, IsAdminUser, CanManageUsers]

    @extend_schema(responses=AdminDeletionStatusSerializer(many=True), tags=["admin"])
    def get(self, request: Request) -> Response:
        del request
        users = User.objects.filter(
            deletion_requested_at__isnull=False, deleted_at__isnull=True
        ).order_by("deletion_requested_at", "pk")
        return Response(
            [
                AdminDeletionStatusSerializer(
                    {"id": user.pk, **get_deletion_status(user).payload()}
                ).data
                for user in users
            ]
        )


class AdminCompleteAccountDeletionView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated, IsAdminUser, CanManageUsers]

    @extend_schema(
        request=None,
        responses={200: DeletionStatusSerializer, 202: DeletionStatusSerializer},
        tags=["admin"],
    )
    def post(self, request: Request, user_id: UUID) -> Response:
        state = request_account_deletion(user_id, None)
        logger.info(
            "Admin processed deletion actor_id=%s target_id=%s status=%s",
            request.user.pk,
            user_id,
            state.status,
        )
        return Response(
            DeletionStatusSerializer(state.payload()).data,
            status=202 if state.status == "pending" else 200,
        )
