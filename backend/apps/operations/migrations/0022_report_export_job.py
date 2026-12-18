import uuid

from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("operations", "0021_report_file_cleanup"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="ReportExportJob",
            fields=[
                ("id", models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False, serialize=False)),
                ("makerspace", models.ForeignKey("makerspaces.Makerspace", on_delete=models.CASCADE, related_name="+")),
                ("requested_by", models.ForeignKey(settings.AUTH_USER_MODEL, null=True,
                                                  on_delete=models.SET_NULL, related_name="+")),
                ("report_key", models.CharField(max_length=80)),
                ("parameters", models.JSONField(default=dict)),
                ("object_key", models.CharField(max_length=255, unique=True)),
                ("status", models.CharField(default="queued", max_length=12)),
                ("failure_code", models.CharField(blank=True, default="", max_length=32)),
                ("disclosure_signature", models.CharField(blank=True, default="", max_length=64)),
                ("size_bytes", models.PositiveBigIntegerField(default=0)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("expires_at", models.DateTimeField(db_index=True)),
            ],
            options={"indexes": [models.Index(fields=["status", "created_at"], name="report_export_job_queue_idx")]},
        ),
    ]
