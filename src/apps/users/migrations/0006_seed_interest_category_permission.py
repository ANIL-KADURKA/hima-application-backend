from typing import Any

from django.db import migrations


PERMISSION_CODE = "admin.interests.manage"


def seed_interest_category_permission(apps: Any, schema_editor: Any) -> None:
    del schema_editor
    Permission = apps.get_model("users", "Permission")
    Role = apps.get_model("users", "Role")
    RolePermission = apps.get_model("users", "RolePermission")

    permission, _ = Permission.objects.get_or_create(
        code=PERMISSION_CODE,
        defaults={
            "name": "Manage Interest Categories",
            "module": "admin",
        },
    )
    admin_role = Role.objects.filter(code="ADMIN").first()
    if admin_role is not None:
        RolePermission.objects.get_or_create(
            role=admin_role,
            permission=permission,
        )


class Migration(migrations.Migration):
    dependencies = [
        ("users", "0005_interestcategory_userprofileinterest_and_more"),
    ]

    operations = [
        migrations.RunPython(
            seed_interest_category_permission,
            migrations.RunPython.noop,
        )
    ]
