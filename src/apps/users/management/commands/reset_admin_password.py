from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.db import transaction

from apps.authentication.daos.impl.django_authentication_dao import (
    DjangoAuthenticationDAO,
)
from apps.authentication.models import AdminCredential, SessionStatus, UserSession
from apps.authentication.utils.admin_passwords import prompt_password_hash


class Command(BaseCommand):
    help = "Reset a provisioned admin password and revoke their active KANYA sessions."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--username", required=True)

    def handle(self, *args: object, **options: object) -> None:
        username = str(options["username"]).strip().lower()
        if not AdminCredential.objects.filter(username=username).exists():
            raise CommandError("No admin credentials match this username.")
        password_hash = prompt_password_hash()

        with transaction.atomic():
            credential = (
                AdminCredential.objects.select_for_update()
                .filter(username=username)
                .first()
            )
            if credential is None:
                raise CommandError("No admin credentials match this username.")
            credential.password_hash = password_hash
            credential.save(update_fields=["password_hash", "updated_at"])

            dao = DjangoAuthenticationDAO()
            sessions = UserSession.objects.filter(
                user_id=credential.user_id, status=SessionStatus.ACTIVE
            ).order_by("pk")
            for session in sessions.iterator():
                dao.revoke_session(session, "admin_password_reset")

        self.stdout.write(
            self.style.SUCCESS("Admin password reset and sessions revoked.")
        )
