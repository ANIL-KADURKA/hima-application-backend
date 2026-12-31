from __future__ import annotations

from typing import TYPE_CHECKING

from django.db import migrations
from django.db.models import F

if TYPE_CHECKING:
    from django.apps.registry import Apps
    from django.db.backends.base.schema import BaseDatabaseSchemaEditor


def migrate_rules(apps: Apps, schema_editor: BaseDatabaseSchemaEditor) -> None:
    alias = schema_editor.connection.alias
    old_rules = apps.get_model("payments", "ReferralRule").objects.using(alias)
    audience_rules = apps.get_model("payments", "ReferralAudienceRule").objects.using(alias)
    for rule in old_rules.all():
        for invitee_role in ("CLIENT", "CREATOR"):
            if invitee_role == "CREATOR" and rule.milestone == "purchase":
                continue
            audience_rules.create(
                role=rule.role,
                invitee_role=invitee_role,
                enabled=rule.enabled,
                reward_amount=rule.reward_amount,
                milestone=rule.milestone,
                required_calls=rule.required_calls,
                minimum_call_seconds=rule.minimum_call_seconds,
            )
    apps.get_model("payments", "ReferralReward").objects.using(alias).update(
        activated_at=F("created_at"),
    )


class Migration(migrations.Migration):
    dependencies = [("payments", "0006_referral_audiences")]

    operations = [
        migrations.RunPython(migrate_rules),
        migrations.DeleteModel(name="ReferralRule"),
    ]
