from datetime import datetime
from uuid import UUID

from django.db.models import QuerySet

from apps.authentication.models import SessionStatus, UserSession
from apps.users.daos.interface.admin_users_dao_interface import AdminUsersDAO
from apps.users.models import AccountStatus, Role, User, UserRole


class DjangoAdminUsersDAO(AdminUsersDAO):
    def list_users(self) -> QuerySet[User]:
        return User.objects.order_by("-created_at")[:100]

    def list_roles(self) -> QuerySet[Role]:
        return Role.objects.order_by("code")

    def get_user(self, user_id: UUID, *, lock: bool = False) -> User | None:
        users = User.objects.select_for_update() if lock else User.objects
        return users.filter(pk=user_id).first()

    def get_role(self, role_code: str) -> Role | None:
        return Role.objects.filter(code=role_code, is_active=True).first()

    def suspend_user(self, user: User, reason: str, now: datetime) -> None:
        user.account_status = AccountStatus.SUSPENDED
        user.save(update_fields=["account_status", "updated_at"])
        UserSession.objects.filter(user=user, status=SessionStatus.ACTIVE).update(
            status=SessionStatus.REVOKED,
            revoked_at=now,
            revoke_reason=f"admin_suspension:{reason}",
            updated_at=now,
        )

    def restore_user(self, user: User) -> None:
        user.account_status = AccountStatus.ACTIVE
        user.save(update_fields=["account_status", "updated_at"])

    def assign_role(self, user: User, role: Role, actor: User) -> None:
        UserRole.objects.get_or_create(
            user=user,
            role=role,
            defaults={"assigned_by": actor},
        )

    def remove_role(self, user: User, role_code: str) -> int:
        removed, _ = UserRole.objects.filter(user=user, role__code=role_code).delete()
        return removed

    def count_admin_assignments(self) -> int:
        return UserRole.objects.filter(role__code="ADMIN", role__is_active=True).count()
