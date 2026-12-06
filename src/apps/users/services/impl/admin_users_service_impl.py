from uuid import UUID

from django.db import transaction
from django.db.models import QuerySet
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError

from apps.users.daos.impl.django_admin_users_dao import DjangoAdminUsersDAO
from apps.users.daos.interface.admin_users_dao_interface import AdminUsersDAO
from apps.users.models import AccountStatus, Role, User


class AdminUsersService:
    def __init__(self, dao: AdminUsersDAO | None = None) -> None:
        self._dao = dao or DjangoAdminUsersDAO()

    def list_users(self) -> QuerySet[User]:
        return self._dao.list_users()

    def list_roles(self) -> QuerySet[Role]:
        return self._dao.list_roles()

    def get_user(self, user_id: UUID) -> User:
        user = self._dao.get_user(user_id)
        if user is None:
            raise NotFound("User not found.")
        return user

    def change_status(
        self,
        actor: User,
        user_id: UUID,
        action: str,
        reason: str,
    ) -> User:
        with transaction.atomic():
            user = self._dao.get_user(user_id, lock=True)
            if user is None:
                raise NotFound("User not found.")
            if user.pk == actor.pk and action == "suspend":
                raise ValidationError(
                    "Administrators cannot suspend their own account."
                )
            if action == "suspend":
                self._dao.suspend_user(user, reason, timezone.now())
            elif user.account_status == AccountStatus.SUSPENDED:
                self._dao.restore_user(user)
            else:
                raise ValidationError("Only suspended accounts can be restored.")
        return user

    def assign_role(self, actor: User, user_id: UUID, role_code: str) -> User:
        with transaction.atomic():
            user = self.get_user(user_id)
            role = self._dao.get_role(role_code)
            if role is None:
                raise NotFound("Role not found.")
            self._dao.assign_role(user, role, actor)
        return user

    def remove_role(self, user_id: UUID, role_code: str) -> tuple[User, bool]:
        with transaction.atomic():
            user = self.get_user(user_id)
            if role_code == "ADMIN" and self._dao.count_admin_assignments() <= 1:
                raise ValidationError("The last administrator role cannot be removed.")
            removed = self._dao.remove_role(user, role_code)
        return user, removed > 0
