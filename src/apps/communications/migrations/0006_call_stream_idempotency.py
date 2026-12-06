import django.db.models
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("communications", "0005_seed_daily_provider"),
    ]

    operations = [
        migrations.AddField(
            model_name="callsession",
            name="idempotency_key",
            field=models.CharField(blank=True, default="", max_length=128),
        ),
        migrations.AddField(
            model_name="livestreamsession",
            name="idempotency_key",
            field=models.CharField(blank=True, default="", max_length=128),
        ),
        migrations.AddConstraint(
            model_name="callsession",
            constraint=models.UniqueConstraint(
                condition=~django.db.models.Q(("idempotency_key", "")),
                fields=("caller", "idempotency_key"),
                name="uq_call_caller_idempotency",
            ),
        ),
        migrations.AddConstraint(
            model_name="livestreamsession",
            constraint=models.UniqueConstraint(
                condition=~django.db.models.Q(("idempotency_key", "")),
                fields=("host_user", "idempotency_key"),
                name="uq_live_stream_host_idempotency",
            ),
        ),
        migrations.AddConstraint(
            model_name="communicationcallprovidersession",
            constraint=models.UniqueConstraint(
                fields=("call_session",),
                name="uq_call_provider_session",
            ),
        ),
        migrations.AddConstraint(
            model_name="livestreamprovidersession",
            constraint=models.UniqueConstraint(
                fields=("live_stream_session",),
                name="uq_livestream_provider_session",
            ),
        ),
    ]
