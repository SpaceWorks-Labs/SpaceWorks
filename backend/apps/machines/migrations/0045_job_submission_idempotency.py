from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("machines", "0044_downtime_tagout_kind")]

    operations = [
        migrations.AddField(
            model_name="machineservicerequest",
            name="submission_key_fingerprint",
            field=models.CharField(blank=True, default="", editable=False, max_length=64),
        ),
        migrations.AddField(
            model_name="machineservicerequest",
            name="submission_payload_fingerprint",
            field=models.CharField(blank=True, default="", editable=False, max_length=64),
        ),
        migrations.AddConstraint(
            model_name="machineservicerequest",
            constraint=models.UniqueConstraint(
                fields=["makerspace", "submission_key_fingerprint"],
                condition=~models.Q(submission_key_fingerprint=""),
                name="uniq_machine_job_submission_key",
            ),
        ),
    ]
