from __future__ import annotations

import logging
from typing import TYPE_CHECKING
from uuid import UUID

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.exceptions import AuthenticationFailed, NotFound, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.authentication.authentication import SessionTokenAuthentication
from apps.communications.models import CallParticipant, ConversationParticipant
from apps.communications.serializers import (
    CallCreateSerializer,
    CallDetailsResponseSerializer,
    CallHistoryQuerySerializer,
    CallHistorySerializer,
    CallParticipantSerializer,
    CallSessionSerializer,
    CallStartResponseSerializer,
    ConversationCreateSerializer,
    ConversationHistorySerializer,
    ConversationInboxSerializer,
    ConversationPinSerializer,
    ConversationReadSerializer,
    ConversationSerializer,
    LiveStreamCohostSerializer,
    LiveStreamCreateSerializer,
    LiveStreamSerializer,
    LiveStreamTokenResponseSerializer,
    MessageCreateSerializer,
    MessageSerializer,
    ProviderTokenSerializer,
)
from apps.communications.services.impl.communication_service_impl import (
    CommunicationsService,
)
from apps.users.models import User
from apps.users.permissions import (
    CanCreateLiveStreams,
    CanJoinLiveStreams,
    CanUseCalls,
    CanUseChat,
)
from apps.users.serializers.social_serializer import DirectoryUserWithPhotoSerializer

if TYPE_CHECKING:
    from django.db.models import QuerySet
    from rest_framework.request import Request

    from apps.communications.models import Conversation, Message

logger = logging.getLogger("apps.api")


def _authenticated_user(request: Request) -> User:
    if not isinstance(request.user, User):
        raise AuthenticationFailed("Authentication is required.")
    return request.user


def _idempotency_key(request: Request) -> str | None:
    value = request.headers.get("Idempotency-Key")
    if value is None:
        return None
    key = value.strip()
    if not key or len(key) > 128:
        raise ValidationError(
            {"Idempotency-Key": "The key must contain 1 to 128 characters."}
        )
    return key


def _provider_token_data(
    provider: str,
    app_id: str,
    token: str,
    expires_in: int,
    uid: str,
    channel: str | None = None,
    room_url: str | None = None,
) -> dict[str, object]:
    result: dict[str, object] = {
        "provider": provider,
        "app_id": app_id,
        "token": token,
        "uid": uid,
        "expires_in": expires_in,
        "room_url": room_url,
    }
    if channel is not None:
        result["channel"] = channel
    return result


class ConversationsView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated, CanUseChat]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "communications"

    @extend_schema(
        summary="List the user's conversations",
        responses=ConversationInboxSerializer(many=True),
        tags=["communications"],
    )
    def get(self, request: Request) -> Response:
        conversations: QuerySet[Conversation] = (
            CommunicationsService().list_conversations(_authenticated_user(request))
        )
        return Response(ConversationInboxSerializer(conversations, many=True).data)

    @extend_schema(
        summary="Create a direct or group conversation",
        request=ConversationCreateSerializer,
        responses={201: ConversationSerializer},
        tags=["communications"],
    )
    def post(self, request: Request) -> Response:
        user = _authenticated_user(request)
        serializer = ConversationCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        conversation = CommunicationsService().create_conversation(
            user=user,
            participant_ids=[UUID(str(value)) for value in data["participant_ids"]],
            conversation_type=str(data["conversation_type"]),
            title=str(data["title"]) if data.get("title") else None,
        )
        logger.info(
            "Conversation created user_id=%s conversation_id=%s type=%s",
            user.pk,
            conversation.pk,
            conversation.conversation_type,
        )
        return Response(ConversationSerializer(conversation).data, status=201)


class ConversationMessagesView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated, CanUseChat]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "communications"

    @extend_schema(
        summary="List recent conversation messages",
        responses=MessageSerializer(many=True),
        tags=["communications"],
    )
    def get(self, request: Request, conversation_id: UUID) -> Response:
        messages: QuerySet[Message] = CommunicationsService().list_messages(
            _authenticated_user(request), conversation_id
        )
        return Response(MessageSerializer(messages, many=True).data)

    @extend_schema(
        summary="Send a conversation message",
        request=MessageCreateSerializer,
        responses={201: MessageSerializer},
        tags=["communications"],
    )
    def post(self, request: Request, conversation_id: UUID) -> Response:
        user = _authenticated_user(request)
        serializer = MessageCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        message = CommunicationsService().create_message(
            user=user,
            conversation_id=conversation_id,
            fields=serializer.validated_data,
        )
        logger.info(
            "Message created user_id=%s conversation_id=%s message_id=%s",
            user.pk,
            conversation_id,
            message.pk,
        )
        return Response(MessageSerializer(message).data, status=201)


class ConversationPinView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated, CanUseChat]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "communications"

    @extend_schema(
        summary="Pin or unpin a conversation for the current user",
        request=ConversationPinSerializer,
        responses={204: None},
        tags=["communications"],
    )
    def put(self, request: Request, conversation_id: UUID) -> Response:
        serializer = ConversationPinSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        updated = ConversationParticipant.objects.filter(
            user=_authenticated_user(request),
            conversation_id=conversation_id,
            is_active=True,
        ).update(is_pinned=serializer.validated_data["is_pinned"])
        if not updated:
            raise NotFound("Conversation not found.")
        return Response(status=204)


class ConversationHistoryView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated, CanUseChat]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "communications"

    @extend_schema(
        summary="Clear or delete conversation history for the current user",
        request=ConversationHistorySerializer,
        responses={204: None},
        tags=["communications"],
    )
    def post(self, request: Request, conversation_id: UUID) -> Response:
        serializer = ConversationHistorySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        CommunicationsService().clear_conversation_history(
            _authenticated_user(request),
            conversation_id,
            delete=serializer.validated_data["action"] == "delete",
        )
        return Response(status=204)


class ConversationReadView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated, CanUseChat]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "communications"

    @extend_schema(
        summary="Mark a conversation read through a message",
        request=ConversationReadSerializer,
        responses={204: None},
        tags=["communications"],
    )
    def post(self, request: Request, conversation_id: UUID) -> Response:
        serializer = ConversationReadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        CommunicationsService().mark_conversation_read(
            _authenticated_user(request),
            conversation_id,
            UUID(str(serializer.validated_data["message_id"])),
            delivered_only=serializer.validated_data["delivered_only"],
        )
        return Response(status=204)


class ChatContactsView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated, CanUseChat]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "communications"

    @extend_schema(
        summary="List users with whom the authenticated user has chatted",
        responses=DirectoryUserWithPhotoSerializer(many=True),
        tags=["communications"],
    )
    def get(self, request: Request) -> Response:
        users = CommunicationsService().list_chat_contacts(_authenticated_user(request))
        return Response(
            DirectoryUserWithPhotoSerializer(
                users.select_related("profile"), many=True
            ).data
        )


class ChatTokenView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated, CanUseChat]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "communications"
    serializer_class = ProviderTokenSerializer

    @extend_schema(
        summary="Create an Agora Chat token",
        responses=ProviderTokenSerializer,
        tags=["communications"],
    )
    def post(self, request: Request) -> Response:
        user = _authenticated_user(request)
        token = CommunicationsService().create_chat_token(user)
        logger.info(
            "Chat provider token issued user_id=%s provider=%s",
            user.pk,
            token.provider_code,
        )
        return Response(
            ProviderTokenSerializer(
                {
                    "provider": token.provider_code,
                    "app_id": token.app_id,
                    "token": token.token,
                    "uid": str(user.pk),
                    "expires_in": token.expires_in,
                }
            ).data
        )


class CallsView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated, CanUseCalls]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "communications"

    @extend_schema(
        summary="List call history",
        description=(
            "Filter the authenticated user's phone-book-style call history by "
            "missed/successful outcome and audio/video type."
        ),
        parameters=[CallHistoryQuerySerializer],
        responses=CallHistorySerializer(many=True),
        tags=["communications"],
    )
    def get(self, request: Request) -> Response:
        serializer = CallHistoryQuerySerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        filters = serializer.validated_data
        user = _authenticated_user(request)
        calls = CommunicationsService().list_calls(
            user,
            str(filters["category"]),
            str(filters["call_type"]) if filters.get("call_type") else None,
        )
        return Response(
            CallHistorySerializer(
                calls,
                many=True,
                context={"user": user},
            ).data
        )

    @extend_schema(
        summary="Start an audio or video call",
        request=CallCreateSerializer,
        responses={201: CallStartResponseSerializer},
        parameters=[
            OpenApiParameter(
                name="Idempotency-Key",
                type=OpenApiTypes.STR,
                location=OpenApiParameter.HEADER,
                required=False,
                description=(
                    "Optional request key (1-128 characters) to safely retry "
                    "call creation."
                ),
            )
        ],
        tags=["communications"],
    )
    def post(self, request: Request) -> Response:
        user = _authenticated_user(request)
        serializer = CallCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        call, token, channel = CommunicationsService().create_call(
            user=user,
            call_type=str(data["call_type"]),
            receiver_id=UUID(str(data["receiver_id"]))
            if data.get("receiver_id")
            else None,
            conversation_id=UUID(str(data["conversation_id"]))
            if data.get("conversation_id")
            else None,
            idempotency_key=_idempotency_key(request),
        )
        logger.info(
            "Call created call_id=%s caller_id=%s type=%s",
            call.pk,
            user.pk,
            call.call_type,
        )
        response_data = {
            "call": CallSessionSerializer(call).data,
            **_provider_token_data(
                token.provider_code,
                token.app_id,
                token.token,
                token.expires_in,
                str(user.pk),
                token.room_name or channel,
                token.room_url,
            ),
        }
        return Response(CallStartResponseSerializer(response_data).data, status=201)


class CallMissedView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated, CanUseCalls]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "communications"

    @extend_schema(
        summary="Mark an unanswered incoming call as missed",
        description=(
            "Use after the incoming call's ring timeout. Only its recipient can "
            "mark a still-ringing one-to-one call as missed."
        ),
        responses=CallHistorySerializer,
        tags=["communications"],
    )
    def post(self, request: Request, call_id: UUID) -> Response:
        user = _authenticated_user(request)
        call = CommunicationsService().mark_call_missed(user, call_id)
        return Response(CallHistorySerializer(call, context={"user": user}).data)


class CallRejectView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated, CanUseCalls]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "communications"

    @extend_schema(
        summary="Reject an incoming call",
        responses=CallHistorySerializer,
        tags=["communications"],
    )
    def post(self, request: Request, call_id: UUID) -> Response:
        user = _authenticated_user(request)
        call = CommunicationsService().reject_call(user, call_id)
        return Response(CallHistorySerializer(call, context={"user": user}).data)


class CallActionView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated, CanUseCalls]
    serializer_class = CallStartResponseSerializer
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "communications"

    @extend_schema(
        summary="Join a call and receive an Agora RTC token",
        responses=CallStartResponseSerializer,
        tags=["communications"],
    )
    def post(self, request: Request, call_id: UUID) -> Response:
        user = _authenticated_user(request)
        call, token, channel = CommunicationsService().join_call(user, call_id)
        response_data = {
            "call": CallSessionSerializer(call).data,
            **_provider_token_data(
                token.provider_code,
                token.app_id,
                token.token,
                token.expires_in,
                str(user.pk),
                token.room_name or channel,
                token.room_url,
            ),
        }
        return Response(CallStartResponseSerializer(response_data).data)


class CallEndView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated, CanUseCalls]
    serializer_class = CallSessionSerializer
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "communications"

    @extend_schema(
        summary="End a call",
        responses=CallSessionSerializer,
        tags=["communications"],
    )
    def post(self, request: Request, call_id: UUID) -> Response:
        call = CommunicationsService().end_call(_authenticated_user(request), call_id)
        return Response(CallSessionSerializer(call).data)


class CallLeaveView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated, CanUseCalls]
    serializer_class = CallSessionSerializer
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "communications"

    @extend_schema(
        summary="Leave a call without ending other group participants' session",
        responses=CallSessionSerializer,
        tags=["communications"],
    )
    def post(self, request: Request, call_id: UUID) -> Response:
        call = CommunicationsService().leave_call(_authenticated_user(request), call_id)
        return Response(CallSessionSerializer(call).data)


class CallDetailsView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated, CanUseCalls]
    serializer_class = CallDetailsResponseSerializer
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "communications"

    @extend_schema(
        summary="Get details for a call participant",
        responses=CallDetailsResponseSerializer,
        tags=["communications"],
    )
    def get(self, request: Request, call_id: UUID) -> Response:
        call, provider, room_url = CommunicationsService().get_call_details(
            _authenticated_user(request), call_id
        )
        return Response(
            {
                "call": CallSessionSerializer(call).data,
                "participants": CallParticipantSerializer(
                    CallParticipant.objects.filter(call_session=call), many=True
                ).data,
                "provider": provider,
                "room_url": room_url,
                "duration_seconds": call.duration_seconds,
            }
        )


class LiveStreamsView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated, CanCreateLiveStreams]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "communications"

    @extend_schema(
        summary="Start a live stream",
        request=LiveStreamCreateSerializer,
        responses={201: LiveStreamTokenResponseSerializer},
        parameters=[
            OpenApiParameter(
                name="Idempotency-Key",
                type=OpenApiTypes.STR,
                location=OpenApiParameter.HEADER,
                required=False,
                description=(
                    "Optional request key (1-128 characters) to safely retry "
                    "stream creation."
                ),
            )
        ],
        tags=["communications"],
    )
    def post(self, request: Request) -> Response:
        user = _authenticated_user(request)
        serializer = LiveStreamCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        stream, token, channel = CommunicationsService().create_live_stream(
            user,
            serializer.validated_data,
            _idempotency_key(request),
        )
        logger.info(
            "Live stream created stream_id=%s host_id=%s",
            stream.pk,
            user.pk,
        )
        return Response(
            {
                "stream": LiveStreamSerializer(stream).data,
                **_provider_token_data(
                    token.provider_code,
                    token.app_id,
                    token.token,
                    token.expires_in,
                    str(user.pk),
                    channel,
                    token.room_url,
                ),
            },
            status=201,
        )


class LiveStreamJoinView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated, CanJoinLiveStreams]
    serializer_class = LiveStreamTokenResponseSerializer
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "communications"

    @extend_schema(
        summary="Join a live stream",
        responses=LiveStreamTokenResponseSerializer,
        tags=["communications"],
    )
    def post(self, request: Request, stream_id: UUID) -> Response:
        user = _authenticated_user(request)
        stream, token, channel = CommunicationsService().join_live_stream(
            user, stream_id
        )
        logger.info(
            "Live stream joined stream_id=%s user_id=%s",
            stream.pk,
            user.pk,
        )
        return Response(
            {
                "stream": LiveStreamSerializer(stream).data,
                **_provider_token_data(
                    token.provider_code,
                    token.app_id,
                    token.token,
                    token.expires_in,
                    str(user.pk),
                    channel,
                    token.room_url,
                ),
            }
        )


class LiveStreamStartView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated, CanCreateLiveStreams]
    serializer_class = LiveStreamTokenResponseSerializer
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "communications"

    @extend_schema(
        summary="Start a scheduled live stream",
        responses=LiveStreamTokenResponseSerializer,
        tags=["communications"],
    )
    def post(self, request: Request, stream_id: UUID) -> Response:
        user = _authenticated_user(request)
        stream, token, channel = CommunicationsService().start_live_stream(
            user, stream_id
        )
        return Response(
            {
                "stream": LiveStreamSerializer(stream).data,
                **_provider_token_data(
                    token.provider_code,
                    token.app_id,
                    token.token,
                    token.expires_in,
                    str(user.pk),
                    token.room_name or channel,
                    token.room_url,
                ),
            }
        )


class LiveStreamCohostView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated, CanCreateLiveStreams]
    serializer_class = LiveStreamTokenResponseSerializer
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "communications"

    @extend_schema(
        summary="Invite a co-host to a live stream",
        request=LiveStreamCohostSerializer,
        responses=LiveStreamTokenResponseSerializer,
        tags=["communications"],
    )
    def post(self, request: Request, stream_id: UUID) -> Response:
        user = _authenticated_user(request)
        serializer = LiveStreamCohostSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        participant, token = CommunicationsService().add_live_stream_cohost(
            user,
            stream_id,
            serializer.validated_data["user_id"],
        )
        stream = participant.live_stream_session
        return Response(
            {
                "stream": LiveStreamSerializer(stream).data,
                **_provider_token_data(
                    token.provider_code,
                    token.app_id,
                    token.token,
                    token.expires_in,
                    str(participant.user.pk),
                    token.room_name,
                    token.room_url,
                ),
            }
        )


class LiveStreamLeaveView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated, CanJoinLiveStreams]
    serializer_class = LiveStreamSerializer
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "communications"

    @extend_schema(
        summary="Leave a live stream",
        responses=LiveStreamSerializer,
        tags=["communications"],
    )
    def post(self, request: Request, stream_id: UUID) -> Response:
        stream = CommunicationsService().leave_live_stream(
            _authenticated_user(request), stream_id
        )
        return Response(LiveStreamSerializer(stream).data)


class LiveStreamEndView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated, CanCreateLiveStreams]
    serializer_class = LiveStreamSerializer
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "communications"

    @extend_schema(
        summary="End a live stream",
        responses=LiveStreamSerializer,
        tags=["communications"],
    )
    def post(self, request: Request, stream_id: UUID) -> Response:
        stream = CommunicationsService().end_live_stream(
            _authenticated_user(request), stream_id
        )
        return Response(LiveStreamSerializer(stream).data)
