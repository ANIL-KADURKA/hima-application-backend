from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0013_alter_userprofile_portrait_mode"),
    ]

    operations = [
        migrations.AddField(
            model_name="userpreferences",
            name="audio_calls_enabled",
            field=models.BooleanField(default=True),
        ),
        migrations.AddField(
            model_name="userpreferences",
            name="video_calls_enabled",
            field=models.BooleanField(default=True),
        ),
    ]
