from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.authentication.authentication import SessionTokenAuthentication
from apps.users.models import User
from apps.users.permissions import CanManageRoles, CanManageUsers, IsAdminUser
from apps.users.serializers.admin_serializer import (
    RoleSerializer,
    UserAdminSerializer,
    UserRoleActionSerializer,
    UserStatusActionSerializer,
)
from apps.users.services.impl.admin_users_service_impl import AdminUsersService

if TYPE_CHECKING:
    from uuid import UUID

    from django.db.models import QuerySet
    from rest_framework.request import Request

logger = logging.getLogger("apps.api")


def _admin_user(request: Request) -> User:
    if not isinstance(request.user, User):
        raise AuthenticationFailed("Authentication is required.")
    return request.user


class AdminUsersView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated, IsAdminUser, CanManageUsers]

    @extend_schema(
        summary="List accounts for administration",
        responses=UserAdminSerializer(many=True),
        tags=["admin"],
    )
    def get(self, request: Request) -> Response:
        del request
        users: QuerySet[User] = AdminUsersService().list_users()
        return Response(UserAdminSerializer(users, many=True).data)


class AdminUserStatusView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated, IsAdminUser, CanManageUsers]

    @extend_schema(
        summary="Suspend or restore an account",
        request=UserStatusActionSerializer,
        responses=UserAdminSerializer,
        tags=["admin"],
    )
    def post(self, request: Request, user_id: UUID) -> Response:
        admin = _admin_user(request)
        serializer = UserStatusActionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        action = serializer.validated_data["action"]
        reason = serializer.validated_data.get("reason", "admin_action")
        target = AdminUsersService().change_status(
            admin,
            user_id,
            action,
            reason,
        )
        logger.info(
            "Admin changed user status actor_id=%s target_id=%s action=%s",
            admin.pk,
            target.pk,
            action,
        )
        return Response(UserAdminSerializer(target).data)


class AdminUserRolesView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated, IsAdminUser, CanManageRoles]

    @extend_schema(
        summary="Get account roles",
        responses=UserAdminSerializer,
        tags=["admin"],
    )
    def get(self, request: Request, user_id: UUID) -> Response:
        del request
        user = AdminUsersService().get_user(user_id)
        return Response(UserAdminSerializer(user).data)

    @extend_schema(
        summary="Assign a system role",
        request=UserRoleActionSerializer,
        responses=UserAdminSerializer,
        tags=["admin"],
    )
    def post(self, request: Request, user_id: UUID) -> Response:
        admin = _admin_user(request)
        serializer = UserRoleActionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        role_code = serializer.validated_data["role_code"]
        user = AdminUsersService().assign_role(
            admin,
            user_id,
            role_code,
        )
        logger.info(
            "Admin assigned role actor_id=%s target_id=%s role=%s",
            admin.pk,
            user.pk,
            role_code,
        )
        return Response(UserAdminSerializer(user).data)

    @extend_schema(
        summary="Remove a system role",
        request=UserRoleActionSerializer,
        responses=UserAdminSerializer,
        tags=["admin"],
    )
    def delete(self, request: Request, user_id: UUID) -> Response:
        admin = _admin_user(request)
        serializer = UserRoleActionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        role_code = serializer.validated_data["role_code"]
        user, removed = AdminUsersService().remove_role(user_id, role_code)
        logger.info(
            "Admin removed role actor_id=%s target_id=%s role=%s",
            admin.pk,
            user.pk,
            role_code,
        )
        return Response({"removed": removed, "user": UserAdminSerializer(user).data})


class AdminRolesView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated, IsAdminUser, CanManageRoles]

    @extend_schema(
        summary="List system roles",
        responses=RoleSerializer(many=True),
        tags=["admin"],
    )
    def get(self, request: Request) -> Response:
        del request
        roles = AdminUsersService().list_roles()
        return Response(RoleSerializer(roles, many=True).data)
