from decimal import Decimal

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("communications", "0007_call_pricing"),
    ]

    operations = [
        migrations.AddField(
            model_name="callpricing",
            name="minimum_withdrawal_inr",
            field=models.DecimalField(
                decimal_places=2,
                default=Decimal("500.00"),
                max_digits=12,
            ),
        ),
        migrations.RemoveConstraint(
            model_name="callpricing",
            name="call_pricing_valid_values",
        ),
        migrations.AddConstraint(
            model_name="callpricing",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    ("audio_coins_per_minute__gt", 0),
                    ("coin_value_inr__gt", 0),
                    ("creator_share_percent__gte", 0),
                    ("creator_share_percent__lte", 100),
                    ("minimum_withdrawal_inr__gt", 0),
                    ("video_coins_per_minute__gt", 0),
                ),
                name="call_pricing_valid_values",
            ),
        ),
    ]
