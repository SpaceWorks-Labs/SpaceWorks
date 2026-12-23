from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("operations", "0025_repair_report_export_download_tickets")]

    operations = [
        migrations.AddField(
            model_name="reportrollupcursor",
            name="bucket_zones",
            field=models.JSONField(blank=True, default=list),
        ),
    ]
