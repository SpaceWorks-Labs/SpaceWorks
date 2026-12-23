from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("data_export", "0001_initial")]

    operations = [
        migrations.AlterField(
            model_name="dataexportjob",
            name="failure_code",
            field=models.CharField(
                blank=True, default="", max_length=32,
                choices=[
                    ("", "None"), ("deadline_exceeded", "Deadline exceeded"),
                    ("integrity_error", "Integrity error"), ("storage_error", "Storage error"),
                    ("quota_exceeded", "Quota exceeded"),
                    ("pii_access_required", "Personal-data window required"),
                    ("internal_error", "Internal error"),
                ],
            ),
        ),
    ]
