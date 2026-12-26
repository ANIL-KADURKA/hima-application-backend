from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("users", "0011_seed_app_languages")]

    operations = [
        migrations.AddField(
            model_name="userprofile",
            name="languages",
            field=models.ManyToManyField(
                blank=True,
                related_name="speaker_profiles",
                to="users.applanguage",
            ),
        ),
    ]
