from typing import Any

from django.db import migrations

ROLE_PERMISSIONS = {
    "ADMIN": [
        "users.creators.discover",
        "users.clients.discover",
        "users.social.use",
    ],
    "CREATOR": [
        "users.clients.discover",
        "users.social.use",
    ],
    "CLIENT": [
        "users.creators.discover",
        "users.social.use",
    ],
}


def seed_social_permissions(apps: Any, schema_editor: Any) -> None:
    del schema_editor
    Permission = apps.get_model("users", "Permission")
    Role = apps.get_model("users", "Role")
    RolePermission = apps.get_model("users", "RolePermission")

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
    for role_code, permission_codes in ROLE_PERMISSIONS.items():
        role = Role.objects.filter(code=role_code).first()
        if role is None:
            continue
        for permission_code in permission_codes:
            RolePermission.objects.get_or_create(
                role=role,
                permission=permissions[permission_code],
            )


class Migration(migrations.Migration):
    dependencies = [
        ("users", "0003_friendrequest_friendship_userfollow"),
    ]

    operations = [
        migrations.RunPython(seed_social_permissions, migrations.RunPython.noop)
    ]
