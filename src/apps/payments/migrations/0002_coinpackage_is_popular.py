from django.db import migrations, models


def mark_plus_package_popular(apps: object, schema_editor: object) -> None:
    del schema_editor
    coin_package = apps.get_model("payments", "CoinPackage")  # type: ignore[attr-defined]
    coin_package.objects.filter(code="plus").update(is_popular=True)


class Migration(migrations.Migration):
    dependencies = [("payments", "0001_initial")]

    operations = [
        migrations.AddField(
            model_name="coinpackage",
            name="is_popular",
            field=models.BooleanField(default=False),
        ),
        migrations.RunPython(mark_plus_package_popular, migrations.RunPython.noop),
        migrations.AddConstraint(
            model_name="coinpackage",
            constraint=models.UniqueConstraint(
                condition=models.Q(is_popular=True),
                fields=("is_popular",),
                name="single_popular_coin_package",
            ),
        ),
    ]
