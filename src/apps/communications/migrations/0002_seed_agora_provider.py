from django.db import migrations
from typing import Any


CAPABILITIES = ("chat", "audio", "video", "live_stream")


def create_agora_provider(apps: Any, schema_editor: Any) -> None:
    del schema_editor
    Provider = apps.get_model("communications", "CommunicationProvider")
    Route = apps.get_model("communications", "CommunicationProviderRoute")

    provider, _ = Provider.objects.get_or_create(
        code="agora",
        defaults={"name": "Agora", "is_active": True},
    )
    for capability in CAPABILITIES:
        Route.objects.get_or_create(
            provider=provider,
            environment="development",
            capability=capability,
            defaults={"is_enabled": True},
        )


class Migration(migrations.Migration):
    dependencies = [("communications", "0001_initial")]

    operations = [
        migrations.RunPython(create_agora_provider, migrations.RunPython.noop)
    ]
