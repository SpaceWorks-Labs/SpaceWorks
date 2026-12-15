from datetime import timedelta

from django.db import migrations, models
from django.utils import timezone


def preserve_live_tickets(apps, schema_editor):
    jobs = apps.get_model("operations", "ReportExportJob").objects.using(schema_editor.connection.alias)
    now = timezone.now()
    # The signed token still enforces its real expiry. A legacy ticket can have at most 45 seconds left.
    latest_expiry = int((now + timedelta(seconds=45)).timestamp())
    pending = jobs.filter(expires_at__gt=now, download_ticket_id__isnull=False).exclude(download_ticket_id="")
    for job in pending.only("pk", "download_ticket_id").iterator():
        # Transfer the ticket so it cannot also be redeemed by the fallback image.
        jobs.filter(pk=job.pk).update(download_tickets={job.download_ticket_id: latest_expiry}, download_ticket_id="")


class Migration(migrations.Migration):
    dependencies = [("operations", "0023_report_export_aggregate_and_browser_download")]

    operations = [
        migrations.AddField(
            model_name="reportexportjob",
            name="download_tickets",
            field=models.JSONField(default=dict, db_default={}),
        ),
        migrations.AlterField(
            model_name="reportexportjob",
            name="download_ticket_id",
            field=models.CharField(max_length=32, null=True, blank=True),
        ),
        migrations.RunPython(preserve_live_tickets, migrations.RunPython.noop),
    ]
