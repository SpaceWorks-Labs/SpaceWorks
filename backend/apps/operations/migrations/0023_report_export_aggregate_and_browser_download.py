import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("operations", "0022_report_export_job")]

    operations = [
        migrations.AlterField(
            model_name="reportexportjob",
            name="makerspace",
            field=models.ForeignKey(
                null=True, on_delete=django.db.models.deletion.CASCADE,
                related_name="+", to="makerspaces.makerspace",
            ),
        ),
        migrations.AddField(
            model_name="reportexportjob",
            name="download_ticket_id",
            field=models.CharField(blank=True, default="", max_length=32),
        ),
        migrations.AlterField(
            model_name="reportfilecleanup",
            name="source_makerspace_id",
            field=models.PositiveBigIntegerField(null=True),
        ),
    ]
