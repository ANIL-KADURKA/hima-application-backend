from django.db import migrations
from typing import Any


ROLE_PERMISSIONS = {
    "ADMIN": [
        "admin.access",
        "admin.users.manage",
        "admin.roles.manage",
        "admin.communication.configure",
        "communications.chat.use",
        "communications.calls.use",
        "communications.live_stream.create",
        "communications.live_stream.join",
    ],
    "CREATOR": [
        "communications.chat.use",
        "communications.calls.use",
        "communications.live_stream.create",
        "communications.live_stream.join",
    ],
    "CLIENT": [
        "communications.chat.use",
        "communications.calls.use",
        "communications.live_stream.join",
    ],
}


def create_system_roles(apps: Any, schema_editor: Any) -> None:
    del schema_editor
    Role = apps.get_model("users", "Role")
    Permission = apps.get_model("users", "Permission")
    RolePermission = apps.get_model("users", "RolePermission")
    UserRole = apps.get_model("users", "UserRole")
    User = apps.get_model("users", "User")

    permissions = {
        code: Permission.objects.get_or_create(
            code=code,
            defaults={
                "name": code.replace(".", " ").replace("_", " ").title(),
                "module": code.split(".", maxsplit=1)[0],
            },
        )[0]
        for codes in ROLE_PERMISSIONS.values()
        for code in codes
    }

    roles = {}
    for code, name in (
        ("ADMIN", "Admin"),
        ("CREATOR", "Creator"),
        ("CLIENT", "Client"),
    ):
        roles[code] = Role.objects.get_or_create(
            code=code,
            defaults={
                "name": name,
                "description": f"System {name.lower()} role.",
                "is_system_role": True,
            },
        )[0]

    for role_code, permission_codes in ROLE_PERMISSIONS.items():
        for permission_code in permission_codes:
            RolePermission.objects.get_or_create(
                role=roles[role_code],
                permission=permissions[permission_code],
            )

    client_role = roles["CLIENT"]
    for user in User.objects.all().iterator():
        UserRole.objects.get_or_create(user=user, role=client_role)


class Migration(migrations.Migration):
    dependencies = [("users", "0001_initial")]

    operations = [migrations.RunPython(create_system_roles, migrations.RunPython.noop)]
