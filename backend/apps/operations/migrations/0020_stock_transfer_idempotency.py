from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("operations", "0019_asset_generation_receipt")]

    operations = [
        migrations.AddField(
            model_name="stocktransfer",
            name="idempotency_key_hash",
            field=models.CharField(blank=True, default="", editable=False, max_length=64),
        ),
        migrations.AddField(
            model_name="stocktransfer",
            name="request_fingerprint",
            field=models.CharField(blank=True, default="", editable=False, max_length=64),
        ),
        migrations.AddConstraint(
            model_name="stocktransfer",
            constraint=models.UniqueConstraint(
                fields=("makerspace", "idempotency_key_hash"),
                condition=~models.Q(idempotency_key_hash=""),
                name="uniq_stock_transfer_idempotency_key",
            ),
        ),
    ]
