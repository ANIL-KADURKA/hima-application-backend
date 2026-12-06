from django.core.management.base import BaseCommand, CommandError, CommandParser

from apps.users.models import Role, User, UserRole


class Command(BaseCommand):
    help = "Grant the system ADMIN role to an existing account."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--email", required=True)

    def handle(self, *args: object, **options: object) -> None:
        del args
        email = str(options["email"]).strip().casefold()
        user = User.objects.filter(email=email).first()
        if user is None:
            raise CommandError(f"No account exists for {email}.")
        role = Role.objects.filter(code="ADMIN", is_active=True).first()
        if role is None:
            raise CommandError("System roles are missing; run migrations first.")
        assignment, created = UserRole.objects.get_or_create(
            user=user,
            role=role,
        )
        del assignment
        if created:
            self.stdout.write(self.style.SUCCESS(f"ADMIN role granted to {email}."))
        else:
            self.stdout.write(f"{email} already has the ADMIN role.")
