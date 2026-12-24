from django.db.models import Q
from django.utils import timezone
from rest_framework.permissions import BasePermission
from rest_framework.request import Request
from rest_framework.views import APIView

from apps.users.models import User, UserRole


class HasRolePermission(BasePermission):
    permission_code = ""

    def has_permission(self, request: Request, view: APIView) -> bool:
        del view
        if not isinstance(request.user, User) or not self.permission_code:
            return False
        return has_role_permission(request.user, self.permission_code)


def has_role_permission(user: User, permission_code: str) -> bool:
    return (
        UserRole.objects.filter(
            user=user,
            role__is_active=True,
            role__role_permissions__permission__code=permission_code,
        )
        .filter(Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now()))
        .exists()
    )


class IsAdminUser(HasRolePermission):
    permission_code = "admin.access"


class CanManageUsers(HasRolePermission):
    permission_code = "admin.users.manage"


class CanManageRoles(HasRolePermission):
    permission_code = "admin.roles.manage"


class CanConfigureCommunications(HasRolePermission):
    permission_code = "admin.communication.configure"


class CanUseChat(HasRolePermission):
    permission_code = "communications.chat.use"


class CanUseCalls(HasRolePermission):
    permission_code = "communications.calls.use"


class CanCreateLiveStreams(HasRolePermission):
    permission_code = "communications.live_stream.create"


class CanJoinLiveStreams(HasRolePermission):
    permission_code = "communications.live_stream.join"


class CanDiscoverCreators(HasRolePermission):
    permission_code = "users.creators.discover"


class CanDiscoverClients(HasRolePermission):
    permission_code = "users.clients.discover"


class CanUseSocialFeatures(HasRolePermission):
    permission_code = "users.social.use"


class CanManageInterestCategories(HasRolePermission):
    permission_code = "admin.interests.manage"
