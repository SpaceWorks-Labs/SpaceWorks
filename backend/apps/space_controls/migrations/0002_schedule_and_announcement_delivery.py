from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("space_controls", "0001_initial")]

    operations = [
        migrations.AddField("spacecontrolstate", "last_schedule_error_at", models.DateTimeField(blank=True, null=True)),
        migrations.AddField("spacecontrolstate", "schedule_retry_at", models.DateTimeField(blank=True, null=True)),
        migrations.AddField("spacecontrolstate", "schedule_failures", models.PositiveSmallIntegerField(default=0)),
        migrations.AddField("platformannouncement", "email_failed_count", models.PositiveIntegerField(default=0)),
        migrations.AddField("platformannouncement", "email_skipped_at", models.DateTimeField(blank=True, null=True)),
        migrations.AddField("platformannouncement", "email_retry_requested", models.BooleanField(default=False)),
        migrations.AddField("platformannouncement", "email_pending", models.BooleanField(default=False)),
        migrations.AddField("platformannouncement", "email_deliveries", models.JSONField(blank=True, default=dict)),
        migrations.AddField("platformannouncement", "submission_key",
                            models.CharField(blank=True, db_index=True, default="", max_length=64)),
        migrations.AddField("platformannouncement", "submission_payload",
                            models.CharField(blank=True, default="", max_length=64)),
    ]
