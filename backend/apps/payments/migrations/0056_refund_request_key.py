from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("payments", "0055_event_money_snapshots")]

    operations = [
        migrations.AddField("refund", "request_key_hash",
                            models.CharField(max_length=64, blank=True, default="", editable=False)),
        migrations.AddConstraint("refund", models.UniqueConstraint(
            fields=["payment", "request_key_hash"], condition=~models.Q(request_key_hash=""),
            name="refund_request_key_once",
        )),
    ]
