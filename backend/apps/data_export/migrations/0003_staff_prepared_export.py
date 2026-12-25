from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("data_export", "0002_failure_code_pii_window")]

    operations = [
        migrations.AddField(
            model_name="dataexportjob",
            name="prepared_by_staff",
            field=models.BooleanField(default=False),
        ),
    ]
