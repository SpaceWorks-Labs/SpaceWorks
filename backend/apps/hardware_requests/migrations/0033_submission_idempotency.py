from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("hardware_requests", "0032_return_quarantine")]

    operations = [
        migrations.AddField(
            model_name="hardwarerequest",
            name="submission_key_fingerprint",
            field=models.CharField(blank=True, default="", max_length=64),
        ),
        migrations.AddField(
            model_name="hardwarerequest",
            name="submission_payload_fingerprint",
            field=models.CharField(blank=True, default="", max_length=64),
        ),
        migrations.AddConstraint(
            model_name="hardwarerequest",
            constraint=models.UniqueConstraint(
                fields=("makerspace", "submission_key_fingerprint"),
                condition=~models.Q(submission_key_fingerprint=""),
                name="uniq_hwreq_submission_key",
            ),
        ),
    ]
