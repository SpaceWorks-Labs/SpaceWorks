"""A disabled NFC tag or PIN value can be assigned again: digests are unique among live rows only.

Not reversible once used: after a disabled value has been assigned again, the old constraint refuses
those rows and the rollback stops part way. Restore the pre-upgrade backup instead; keep the rows.
"""
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("devices", "0016_recording_storage_and_media_retry")]

    operations = [
        migrations.RemoveConstraint("adaptercredential", "adapter_credential_digest_once"),
        migrations.AddConstraint(
            "adaptercredential", models.UniqueConstraint(
                fields=("makerspace", "kind", "digest"), condition=models.Q(disabled_at__isnull=True),
                name="adapter_credential_digest_once",
            ),
        ),
    ]
