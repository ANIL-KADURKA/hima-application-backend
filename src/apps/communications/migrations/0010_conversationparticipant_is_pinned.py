from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("communications", "0009_contact_blocks")]

    operations = [
        migrations.AddField(
            model_name="conversationparticipant",
            name="is_pinned",
            field=models.BooleanField(default=False),
        ),
    ]
