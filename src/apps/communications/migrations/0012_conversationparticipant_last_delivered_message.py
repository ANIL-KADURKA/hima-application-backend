import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("communications", "0011_conversationparticipant_chat_cleared_at")]

    operations = [
        migrations.AddField(
            model_name="conversationparticipant",
            name="last_delivered_message",
            field=models.ForeignKey(
                to="communications.message",
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="+",
                null=True,
                blank=True,
            ),
        ),
    ]
