from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("communications", "0010_conversationparticipant_is_pinned")]

    operations = [
        migrations.AddField(
            model_name="conversationparticipant",
            name="chat_cleared_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
