from __future__ import annotations

from typing import TYPE_CHECKING

from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import AuthenticationFailed, NotFound, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.authentication.authentication import SessionTokenAuthentication
from apps.users.models import (
    AccountStatus,
    FriendRequest,
    FriendRequestStatus,
    Friendship,
    InterestCategory,
    User,
    UserFollow,
    UserRole,
)
from apps.users.permissions import (
    CanDiscoverClients,
    CanDiscoverCreators,
    CanUseSocialFeatures,
)
from apps.users.serializers.profile_serializer import PublicUserProfileSerializer
from apps.users.serializers.social_serializer import (
    DirectoryQuerySerializer,
    DirectoryUserSerializer,
    DirectoryUserWithPhotoSerializer,
    FriendRequestCreateSerializer,
    FriendRequestQuerySerializer,
    FriendRequestSerializer,
    FriendsQuerySerializer,
    RecentCreatorSerializer,
)

if TYPE_CHECKING:
    from uuid import UUID

    from django.db.models import QuerySet
    from rest_framework.request import Request


def _authenticated_user(request: Request) -> User:
    if not isinstance(request.user, User):
        raise AuthenticationFailed("Authentication is required.")
    return request.user


def _role_user_ids(role_code: str) -> QuerySet[UserRole]:
    now = timezone.now()
    return UserRole.objects.filter(
        role__code=role_code,
        role__is_active=True,
    ).filter(Q(expires_at__isnull=True) | Q(expires_at__gt=now))


def _filter_directory_users(
    users: QuerySet[User],
    filters: dict[str, object],
) -> QuerySet[User]:
    category_code = filters.get("category")
    if isinstance(category_code, str):
        category_exists = InterestCategory.objects.filter(
            code=category_code,
            is_active=True,
        ).exists()
        if not category_exists:
            raise ValidationError(
                {"category": "This active interest category does not exist."}
            )
        users = users.filter(
            profile__interests__code=category_code,
            profile__interests__is_active=True,
        )

    users = users.distinct()
    if filters.get("sort") == "new":
        return users.order_by("-created_at", "full_name", "user_name")
    return users.order_by("full_name", "user_name")


class PublicUserProfileView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated, CanUseSocialFeatures]

    @extend_schema(
        summary="Get a public user profile",
        responses=PublicUserProfileSerializer,
        tags=["users"],
    )
    def get(self, request: Request, user_id: UUID) -> Response:
        del request
        user = (
            User.objects.filter(pk=user_id, account_status=AccountStatus.ACTIVE)
            .select_related("profile", "preferences__language")
            .first()
        )
        if user is None:
            raise NotFound("Active user not found.")
        return Response(PublicUserProfileSerializer(user).data)


class CreatorsView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated, CanDiscoverCreators]

    @extend_schema(
        summary="List active creator accounts",
        parameters=[DirectoryQuerySerializer],
        responses=DirectoryUserWithPhotoSerializer(many=True),
        tags=["users"],
    )
    def get(self, request: Request) -> Response:
        serializer = DirectoryQuerySerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        creators = User.objects.filter(
            account_status=AccountStatus.ACTIVE,
            user_roles__in=_role_user_ids("CREATOR"),
        ).exclude(pk=_authenticated_user(request).pk)
        creators = _filter_directory_users(creators, serializer.validated_data)
        return Response(
            DirectoryUserWithPhotoSerializer(
                creators.select_related("profile"), many=True
            ).data
        )


class RecentCreatorsView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated, CanDiscoverClients]

    @extend_schema(
        summary="List recently joined creators",
        responses=RecentCreatorSerializer(many=True),
        tags=["users"],
    )
    def get(self, request: Request) -> Response:
        creators = (
            User.objects.filter(
                account_status=AccountStatus.ACTIVE,
                user_roles__in=_role_user_ids("CREATOR"),
            )
            .exclude(pk=_authenticated_user(request).pk)
            .annotate(joined_at=F("user_roles__assigned_at"))
            .select_related("profile")
            .order_by("-joined_at", "pk")[:12]
        )
        return Response(RecentCreatorSerializer(creators, many=True).data)


class ClientsView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated, CanDiscoverClients]

    @extend_schema(
        summary="List active client accounts",
        parameters=[DirectoryQuerySerializer],
        responses=DirectoryUserWithPhotoSerializer(many=True),
        tags=["users"],
    )
    def get(self, request: Request) -> Response:
        serializer = DirectoryQuerySerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        clients = User.objects.filter(
            account_status=AccountStatus.ACTIVE,
            user_roles__in=_role_user_ids("CLIENT"),
        ).exclude(pk=_authenticated_user(request).pk)
        clients = _filter_directory_users(clients, serializer.validated_data)
        return Response(
            DirectoryUserWithPhotoSerializer(
                clients.select_related("profile"), many=True
            ).data
        )


class FollowersView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated, CanUseSocialFeatures]

    @extend_schema(
        summary="List accounts following the authenticated user",
        responses=DirectoryUserWithPhotoSerializer(many=True),
        tags=["users"],
    )
    def get(self, request: Request) -> Response:
        user = _authenticated_user(request)
        followers = User.objects.filter(
            following_relationships__followed=user,
            account_status=AccountStatus.ACTIVE,
        ).order_by("full_name", "user_name")
        return Response(
            DirectoryUserWithPhotoSerializer(
                followers.select_related("profile"), many=True
            ).data
        )


class FollowingView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated, CanUseSocialFeatures]

    @extend_schema(
        summary="List accounts followed by the authenticated user",
        responses=DirectoryUserWithPhotoSerializer(many=True),
        tags=["users"],
    )
    def get(self, request: Request) -> Response:
        user = _authenticated_user(request)
        following = User.objects.filter(
            follower_relationships__follower=user,
            account_status=AccountStatus.ACTIVE,
        ).order_by("full_name", "user_name")
        return Response(
            DirectoryUserWithPhotoSerializer(
                following.select_related("profile"), many=True
            ).data
        )


class FriendsView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated, CanUseSocialFeatures]

    @extend_schema(
        summary="List friends, optionally filtered by interest category",
        parameters=[FriendsQuerySerializer],
        responses=DirectoryUserWithPhotoSerializer(many=True),
        tags=["users"],
    )
    def get(self, request: Request) -> Response:
        user = _authenticated_user(request)
        serializer = FriendsQuerySerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        friends = User.objects.filter(
            Q(friendships_as_low_user__user_high=user)
            | Q(friendships_as_high_user__user_low=user),
            account_status=AccountStatus.ACTIVE,
        )
        category_code = serializer.validated_data.get("category")
        if category_code:
            category_exists = InterestCategory.objects.filter(
                code=category_code,
                is_active=True,
            ).exists()
            if not category_exists:
                raise ValidationError(
                    {"category": "This active interest category does not exist."}
                )
            friends = friends.filter(
                profile__interests__code=category_code,
                profile__interests__is_active=True,
            )
        friends = friends.distinct().order_by("full_name", "user_name")
        return Response(
            DirectoryUserWithPhotoSerializer(
                friends.select_related("profile"), many=True
            ).data
        )


class FollowActionView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated, CanUseSocialFeatures]

    @extend_schema(
        summary="Follow another active account",
        responses={201: DirectoryUserSerializer, 200: DirectoryUserSerializer},
        tags=["users"],
    )
    def post(self, request: Request, user_id: UUID) -> Response:
        user = _authenticated_user(request)
        if user.pk == user_id:
            raise ValidationError({"user_id": "You cannot follow yourself."})
        followed = User.objects.filter(
            pk=user_id,
            account_status=AccountStatus.ACTIVE,
        ).first()
        if followed is None:
            raise NotFound("Active user not found.")
        _, created = UserFollow.objects.get_or_create(follower=user, followed=followed)
        return Response(
            DirectoryUserSerializer(followed).data,
            status=201 if created else 200,
        )

    @extend_schema(
        summary="Unfollow another account",
        responses={204: None},
        tags=["users"],
    )
    def delete(self, request: Request, user_id: UUID) -> Response:
        user = _authenticated_user(request)
        UserFollow.objects.filter(follower=user, followed_id=user_id).delete()
        return Response(status=204)


class FriendRequestsView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated, CanUseSocialFeatures]

    @extend_schema(
        summary="List or send friend requests",
        parameters=[FriendRequestQuerySerializer],
        responses={
            200: FriendRequestSerializer(many=True),
            201: FriendRequestSerializer,
        },
        tags=["users"],
    )
    def get(self, request: Request) -> Response:
        user = _authenticated_user(request)
        query_serializer = FriendRequestQuerySerializer(data=request.query_params)
        query_serializer.is_valid(raise_exception=True)
        filters = query_serializer.validated_data
        direction = filters["direction"]
        requests = FriendRequest.objects.select_related(
            "sender__profile", "receiver__profile"
        )
        if direction == "incoming":
            requests = requests.filter(receiver=user)
        elif direction == "outgoing":
            requests = requests.filter(sender=user)
        else:
            requests = requests.filter(Q(sender=user) | Q(receiver=user))
        if "status" in filters:
            requests = requests.filter(status=filters["status"])
        requests = requests.order_by("-created_at")
        return Response(FriendRequestSerializer(requests, many=True).data)

    @extend_schema(
        summary="Send a friend request",
        request=FriendRequestCreateSerializer,
        responses={201: FriendRequestSerializer},
        tags=["users"],
    )
    def post(self, request: Request) -> Response:
        user = _authenticated_user(request)
        serializer = FriendRequestCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        receiver_id = serializer.validated_data["receiver_id"]
        if user.pk == receiver_id:
            raise ValidationError({"receiver_id": "You cannot add yourself."})
        receiver = User.objects.filter(
            pk=receiver_id,
            account_status=AccountStatus.ACTIVE,
        ).first()
        if receiver is None:
            raise NotFound("Active user not found.")
        low_id, high_id = sorted((user.pk, receiver.pk), key=str)
        if Friendship.objects.filter(
            user_low_id=low_id,
            user_high_id=high_id,
        ).exists():
            raise ValidationError("These accounts are already friends.")
        if FriendRequest.objects.filter(
            sender=receiver,
            receiver=user,
            status=FriendRequestStatus.PENDING,
        ).exists():
            raise ValidationError(
                "This user has already sent you a pending friend request."
            )
        with transaction.atomic():
            friend_request, created = FriendRequest.objects.get_or_create(
                sender=user,
                receiver=receiver,
                defaults={"status": FriendRequestStatus.PENDING},
            )
            if not created:
                friend_request = FriendRequest.objects.select_for_update().get(
                    pk=friend_request.pk
                )
                if friend_request.status == FriendRequestStatus.PENDING:
                    raise ValidationError("A pending friend request already exists.")
                if friend_request.status == FriendRequestStatus.ACCEPTED:
                    raise ValidationError("These accounts are already friends.")
                friend_request.status = FriendRequestStatus.PENDING
                friend_request.created_at = timezone.now()
                friend_request.responded_at = None
                friend_request.save(
                    update_fields=["status", "created_at", "responded_at"]
                )
        return Response(FriendRequestSerializer(friend_request).data, status=201)


class FriendRequestResponseView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated, CanUseSocialFeatures]

    @extend_schema(
        summary="Accept a pending incoming friend request",
        responses=FriendRequestSerializer,
        tags=["users"],
    )
    def post(self, request: Request, request_id: UUID) -> Response:
        return self._respond(request, request_id, FriendRequestStatus.ACCEPTED)

    def _respond(
        self,
        request: Request,
        request_id: UUID,
        status: FriendRequestStatus,
    ) -> Response:
        user = _authenticated_user(request)
        with transaction.atomic():
            friend_request = (
                FriendRequest.objects.select_for_update()
                .filter(pk=request_id, receiver=user)
                .first()
            )
            if friend_request is None:
                raise NotFound("Friend request not found.")
            if friend_request.status != FriendRequestStatus.PENDING:
                raise ValidationError("Only pending requests can be responded to.")
            friend_request.status = status
            friend_request.responded_at = timezone.now()
            friend_request.save(update_fields=["status", "responded_at"])
            if status == FriendRequestStatus.ACCEPTED:
                low_id, high_id = sorted(
                    (friend_request.sender.pk, friend_request.receiver.pk),
                    key=str,
                )
                Friendship.objects.get_or_create(
                    user_low_id=low_id,
                    user_high_id=high_id,
                )
        return Response(FriendRequestSerializer(friend_request).data)


class FriendRequestRejectView(FriendRequestResponseView):
    @extend_schema(
        summary="Reject a pending incoming friend request",
        responses=FriendRequestSerializer,
        tags=["users"],
    )
    def post(self, request: Request, request_id: UUID) -> Response:
        return self._respond(request, request_id, FriendRequestStatus.REJECTED)


class FriendRequestCancelView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated, CanUseSocialFeatures]

    @extend_schema(
        summary="Cancel a pending outgoing friend request",
        responses={204: None},
        tags=["users"],
    )
    def delete(self, request: Request, request_id: UUID) -> Response:
        user = _authenticated_user(request)
        with transaction.atomic():
            friend_request = (
                FriendRequest.objects.select_for_update()
                .filter(
                    pk=request_id,
                    sender=user,
                    status=FriendRequestStatus.PENDING,
                )
                .first()
            )
            if friend_request is None:
                raise NotFound("Pending outgoing friend request not found.")
            friend_request.status = FriendRequestStatus.CANCELLED
            friend_request.responded_at = timezone.now()
            friend_request.save(update_fields=["status", "responded_at"])
        return Response(status=204)
