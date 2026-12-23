"""Retry back-off column for storage-reservation receipts (line-spaces-03-r2, O2)."""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("makerspaces", "0170_encrypt_legacy_integration_secrets"),
    ]

    operations = [
        migrations.AddField(
            model_name="storagequotareservation",
            name="next_attempt_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
