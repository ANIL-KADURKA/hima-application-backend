from django.db import migrations
from typing import Any


CAPABILITIES = ("chat", "audio", "video", "live_stream")


def create_agora_capabilities(apps: Any, schema_editor: Any) -> None:
    del schema_editor
    Provider = apps.get_model("communications", "CommunicationProvider")
    Capability = apps.get_model(
        "communications", "CommunicationProviderCapability"
    )
    provider = Provider.objects.get(code="agora")
    for capability in CAPABILITIES:
        Capability.objects.get_or_create(
            provider=provider,
            capability=capability,
            defaults={"is_supported": True},
        )


class Migration(migrations.Migration):
    dependencies = [
        ("communications", "0003_messageattachment_communicationconversationprovider_and_more")
    ]

    operations = [
        migrations.RunPython(create_agora_capabilities, migrations.RunPython.noop)
    ]
