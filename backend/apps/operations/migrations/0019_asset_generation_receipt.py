import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("operations", "0018_stock_ledger_append_only"),
        ("makerspaces", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="AssetGenerationReceipt",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("key_fingerprint", models.CharField(max_length=64)),
                ("request_fingerprint", models.CharField(max_length=64)),
                ("result", models.JSONField()),
                ("makerspace", models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE, related_name="+", to="makerspaces.makerspace",
                )),
            ],
            options={
                "constraints": [models.UniqueConstraint(
                    fields=("makerspace", "key_fingerprint"), name="uniq_asset_generation_key",
                )],
            },
        ),
    ]
