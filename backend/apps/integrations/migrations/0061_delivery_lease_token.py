"""Lease token on delivery logs so a stale worker cannot write after a takeover."""
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("integrations", "0060_canonical_email_identity")]
    operations = [
        migrations.AddField(model_name="emaillog", name="lease_token",
                            field=models.CharField(blank=True, default="", db_default="", max_length=32)),
        migrations.AddField(model_name="notificationdeliverylog", name="lease_token",
                            field=models.CharField(blank=True, default="", db_default="", max_length=32)),
    ]
