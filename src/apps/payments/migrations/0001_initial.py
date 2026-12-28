import uuid

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def seed_coin_packages(apps: object, schema_editor: object) -> None:
    del schema_editor
    coin_package = apps.get_model("payments", "CoinPackage")  # type: ignore[attr-defined]
    coin_package.objects.bulk_create(
        [
            coin_package(code="starter", name="Starter", base_coins=100, bonus_coins=0, price_inr="99.00", display_order=10),
            coin_package(code="plus", name="Plus", base_coins=250, bonus_coins=25, price_inr="249.00", display_order=20),
            coin_package(code="max", name="Max", base_coins=500, bonus_coins=75, price_inr="499.00", display_order=30),
        ]
    )


class Migration(migrations.Migration):
    initial = True
    dependencies = [migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.CreateModel(
            name="CoinPackage",
            fields=[
                ("created_at", models.DateTimeField(auto_now_add=True)), ("updated_at", models.DateTimeField(auto_now=True)),
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("code", models.CharField(max_length=40, unique=True)), ("name", models.CharField(max_length=80)),
                ("base_coins", models.PositiveIntegerField()), ("bonus_coins", models.PositiveIntegerField(default=0)),
                ("price_inr", models.DecimalField(decimal_places=2, max_digits=10)), ("is_active", models.BooleanField(default=True)),
                ("display_order", models.PositiveSmallIntegerField(default=0)),
            ],
            options={"db_table": "coin_packages", "ordering": ["display_order", "price_inr", "id"], "constraints": [models.CheckConstraint(condition=models.Q(("base_coins__gt", 0), ("price_inr__gt", 0)), name="coin_package_positive_values")]},
        ),
        migrations.CreateModel(
            name="CoinPurchase",
            fields=[
                ("created_at", models.DateTimeField(auto_now_add=True)), ("updated_at", models.DateTimeField(auto_now=True)),
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("package_name", models.CharField(max_length=80)), ("coins", models.PositiveIntegerField()),
                ("amount_inr", models.DecimalField(decimal_places=2, max_digits=10)),
                ("status", models.CharField(choices=[("pending", "Pending"), ("completed", "Completed"), ("failed", "Failed"), ("refunded", "Refunded")], default="pending", max_length=20)),
                ("provider", models.CharField(blank=True, max_length=40)), ("provider_reference", models.CharField(blank=True, max_length=255)),
                ("package", models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="purchases", to="payments.coinpackage")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="coin_purchases", to=settings.AUTH_USER_MODEL)),
            ], options={"db_table": "coin_purchases", "ordering": ["-created_at", "-id"]},
        ),
        migrations.CreateModel(
            name="Wallet",
            fields=[
                ("created_at", models.DateTimeField(auto_now_add=True)), ("updated_at", models.DateTimeField(auto_now=True)),
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("balance", models.PositiveBigIntegerField(default=0)),
                ("user", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="wallet", to=settings.AUTH_USER_MODEL)),
            ], options={"db_table": "wallets"},
        ),
        migrations.CreateModel(
            name="WalletTransaction",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("transaction_type", models.CharField(choices=[("purchase", "Purchase"), ("call_charge", "Call charge"), ("refund", "Refund"), ("reward", "Reward"), ("adjustment", "Adjustment")], max_length=30)),
                ("amount", models.BigIntegerField()), ("balance_after", models.PositiveBigIntegerField()),
                ("description", models.CharField(max_length=255)), ("reference_id", models.UUIDField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("wallet", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="transactions", to="payments.wallet")),
            ], options={"db_table": "wallet_transactions", "ordering": ["-created_at", "-id"], "constraints": [models.CheckConstraint(condition=models.Q(("amount", 0), _negated=True), name="wallet_transaction_nonzero_amount")]},
        ),
        migrations.RunPython(seed_coin_packages, migrations.RunPython.noop),
    ]
