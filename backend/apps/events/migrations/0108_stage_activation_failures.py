"""Catch-up activation records who it skipped and why, and can end as partial."""
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("events", "0107_speaker_entitlement_source")]

    operations = [
        migrations.AddField(
            model_name="stageactivationjob",
            name="failures",
            field=models.JSONField(blank=True, default=list),
        ),
        migrations.AlterField(
            model_name="stageactivationjob",
            name="state",
            field=models.CharField(
                max_length=12, default="pending",
                choices=[(v, v) for v in ("pending", "completed", "partial", "cancelled")],
            ),
        ),
    ]
