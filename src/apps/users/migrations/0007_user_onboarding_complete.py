from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("users", "0006_seed_interest_category_permission")]

    operations = [
        migrations.AddField(
            model_name="user",
            name="onboarding_complete",
            field=models.BooleanField(default=True),
        ),
        migrations.AlterField(
            model_name="user",
            name="onboarding_complete",
            field=models.BooleanField(default=False),
        ),
    ]
