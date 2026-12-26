from decimal import Decimal

from django.db import models

from apps.core.models import TimestampedModel


class CallPricing(TimestampedModel):
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    coin_value_inr = models.DecimalField(
        max_digits=10, decimal_places=2, default=Decimal("0.50")
    )
    audio_coins_per_minute = models.PositiveIntegerField(default=10)
    video_coins_per_minute = models.PositiveIntegerField(default=20)
    creator_share_percent = models.DecimalField(
        max_digits=5, decimal_places=2, default=Decimal("70.00")
    )
    minimum_withdrawal_inr = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("500.00")
    )

    @property
    def platform_share_percent(self) -> Decimal:
        return Decimal("100.00") - self.creator_share_percent

    class Meta(TimestampedModel.Meta):
        abstract = False
        db_table = "call_pricing"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(id=1), name="call_pricing_singleton"
            ),
            models.CheckConstraint(
                condition=models.Q(
                    coin_value_inr__gt=0,
                    audio_coins_per_minute__gt=0,
                    video_coins_per_minute__gt=0,
                    creator_share_percent__gte=0,
                    creator_share_percent__lte=100,
                    minimum_withdrawal_inr__gt=0,
                ),
                name="call_pricing_valid_values",
            ),
        ]
