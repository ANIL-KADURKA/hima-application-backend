from typing import Any

from django.db import migrations

LANGUAGES = [
    ("en", "English", "English", 1),
    ("hi", "Hindi", "हिन्दी", 2),
    ("te", "Telugu", "తెలుగు", 3),
    ("ta", "Tamil", "தமிழ்", 4),
    ("kn", "Kannada", "ಕನ್ನಡ", 5),
    ("ml", "Malayalam", "മലയാളം", 6),
]


def seed_languages(apps: Any, schema_editor: Any) -> None:
    del schema_editor
    language_model = apps.get_model("users", "AppLanguage")
    for code, name, native_name, display_order in LANGUAGES:
        language_model.objects.update_or_create(
            language_code=code,
            defaults={
                "language_name": name,
                "native_name": native_name,
                "is_active": True,
                "display_order": display_order,
            },
        )


def remove_seeded_languages(apps: Any, schema_editor: Any) -> None:
    del schema_editor
    language_model = apps.get_model("users", "AppLanguage")
    language_model.objects.filter(
        language_code__in=[language[0] for language in LANGUAGES]
    ).delete()


class Migration(migrations.Migration):
    dependencies = [("users", "0010_unique_username_case_insensitive")]

    operations = [migrations.RunPython(seed_languages, remove_seeded_languages)]
