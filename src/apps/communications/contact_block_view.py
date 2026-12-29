from __future__ import annotations

from typing import TYPE_CHECKING

from django.db import transaction
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import AuthenticationFailed, NotFound, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.authentication.authentication import SessionTokenAuthentication
from apps.communications.models import (
    ContactBlock,
    ContactBlockScope,
    Conversation,
    ConversationParticipant,
    ConversationType,
)
from apps.users.models import User
from apps.users.permissions import CanUseSocialFeatures
from apps.users.serializers.social_serializer import DirectoryUserWithPhotoSerializer

if TYPE_CHECKING:
    from uuid import UUID

    from rest_framework.request import Request


class ContactBlockInputSerializer(serializers.Serializer[dict[str, object]]):
    scope = serializers.ChoiceField(choices=ContactBlockScope.choices)
    delete_chat = serializers.BooleanField(default=False)


class ContactBlockStateSerializer(serializers.Serializer[dict[str, object]]):
    scope = serializers.ChoiceField(choices=ContactBlockScope.choices, allow_null=True)


class ContactBlockListSerializer(serializers.ModelSerializer[ContactBlock]):
    blocked = DirectoryUserWithPhotoSerializer(read_only=True)

    class Meta:  # pyright: ignore[reportIncompatibleVariableOverride]
        model = ContactBlock
        fields = ["blocked", "scope", "created_at"]
        read_only_fields = fields


class ContactBlockListView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated, CanUseSocialFeatures]

    @extend_schema(
        responses=ContactBlockListSerializer(many=True), tags=["communications"]
    )
    def get(self, request: Request) -> Response:
        if not isinstance(request.user, User):
            raise AuthenticationFailed("Authentication is required.")
        blocks = (
            ContactBlock.objects.filter(blocker=request.user)
            .select_related("blocked__profile")
            .order_by("-created_at", "-pk")
        )
        return Response(ContactBlockListSerializer(blocks, many=True).data)


class ContactBlockView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated, CanUseSocialFeatures]

    def _actor(self, request: Request, user_id: UUID) -> User:
        if not isinstance(request.user, User):
            raise AuthenticationFailed("Authentication is required.")
        if request.user.pk == user_id:
            raise ValidationError({"user_id": "You cannot block yourself."})
        return request.user

    @extend_schema(responses=ContactBlockStateSerializer, tags=["communications"])
    def get(self, request: Request, user_id: UUID) -> Response:
        actor = self._actor(request, user_id)
        scope = (
            ContactBlock.objects.filter(blocker=actor, blocked_id=user_id)
            .values_list("scope", flat=True)
            .first()
        )
        return Response({"scope": scope})

    @extend_schema(
        request=ContactBlockInputSerializer,
        responses=ContactBlockStateSerializer,
        tags=["communications"],
    )
    def put(self, request: Request, user_id: UUID) -> Response:
        actor = self._actor(request, user_id)
        if not User.objects.filter(pk=user_id).exists():
            raise NotFound("Profile not found.")
        serializer = ContactBlockInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        with transaction.atomic():
            direct_chats = list(
                Conversation.objects.select_for_update(of=("self",))
                .filter(
                    conversation_type=ConversationType.ONE_TO_ONE,
                    participants__user=actor,
                    participants__is_active=True,
                )
                .filter(participants__user_id=user_id)
                .order_by("pk")
            )
            rule, _ = ContactBlock.objects.update_or_create(
                blocker=actor, blocked_id=user_id, defaults={"scope": data["scope"]}
            )
            if data["delete_chat"]:
                ConversationParticipant.objects.filter(
                    user=actor, conversation__in=direct_chats, is_active=True
                ).update(
                    chat_deleted_at=timezone.now(), unread_count=0, is_pinned=False
                )

        return Response({"scope": rule.scope})

    @extend_schema(responses={204: None}, tags=["communications"])
    def delete(self, request: Request, user_id: UUID) -> Response:
        actor = self._actor(request, user_id)
        ContactBlock.objects.filter(blocker=actor, blocked_id=user_id).delete()
        return Response(status=204)
