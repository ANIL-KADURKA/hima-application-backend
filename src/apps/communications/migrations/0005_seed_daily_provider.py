from typing import Any

from django.db import migrations


CAPABILITIES = ("audio", "video", "live_stream")


def create_daily_provider(apps: Any, schema_editor: Any) -> None:
    del schema_editor
    Provider = apps.get_model("communications", "CommunicationProvider")
    Capability = apps.get_model(
        "communications", "CommunicationProviderCapability"
    )
    provider, _ = Provider.objects.get_or_create(
        code="daily",
        defaults={"name": "Daily.co", "is_active": True},
    )
    for capability in CAPABILITIES:
        Capability.objects.get_or_create(
            provider=provider,
            capability=capability,
            defaults={"is_supported": True},
        )


class Migration(migrations.Migration):
    dependencies = [
        ("communications", "0004_seed_agora_capabilities"),
    ]

    operations = [
        migrations.RunPython(create_daily_provider, migrations.RunPython.noop),
    ]
