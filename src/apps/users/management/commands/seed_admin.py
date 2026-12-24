import re

from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.db import transaction

from apps.authentication.models import AdminCredential
from apps.authentication.utils.admin_passwords import (
    ADMIN_USERNAME_PATTERN,
    prompt_password_hash,
)
from apps.users.models import Role, User, UserRole


class Command(BaseCommand):
    help = "Provision an admin username and prompt for its password."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--username", required=True)
        existing_account = parser.add_mutually_exclusive_group()
        existing_account.add_argument("--email")
        existing_account.add_argument("--phone")

    def handle(self, *args: object, **options: object) -> None:
        username = str(options["username"]).strip()
        if not re.fullmatch(ADMIN_USERNAME_PATTERN, username):
            raise CommandError(
                "Use 3–64 letters, numbers, dots, underscores or hyphens."
            )
        username = username.lower()
        existing_account = {
            field: value.strip().casefold()
            for field, option in (("email", "email"), ("phone_number", "phone"))
            if isinstance(value := options.get(option), str)
        }
        if AdminCredential.objects.filter(username=username).exists():
            raise CommandError(
                "That username is taken. Use reset_admin_password to reset it."
            )
        password_hash = prompt_password_hash()

        with transaction.atomic():
            role = Role.objects.filter(code="ADMIN", is_active=True).first()
            if role is None:
                raise CommandError("System roles are missing. Run migrations first.")
            if existing_account:
                user = (
                    User.objects.select_for_update().filter(**existing_account).first()
                )
                if user is None:
                    raise CommandError("No existing account matches those details.")
                if not user.is_active:
                    raise CommandError("The account must be active.")
                if AdminCredential.objects.filter(user=user).exists():
                    raise CommandError("That account already has admin credentials.")
            else:
                user = User.objects.create()

            _, created = AdminCredential.objects.get_or_create(
                username=username,
                defaults={"user": user, "password_hash": password_hash},
            )
            if not created:
                raise CommandError("That username is already taken.")
            UserRole.objects.update_or_create(
                user=user, role=role, defaults={"expires_at": None}
            )
        self.stdout.write(
            self.style.SUCCESS(f"Admin access provisioned for {username}.")
        )
