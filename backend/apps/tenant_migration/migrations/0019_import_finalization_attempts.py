from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("tenant_migration", "0018_source_gate_archive_records")]

    operations = [
        migrations.AddField(
            model_name="tenantimportjob",
            name="finalization_attempts",
            field=models.PositiveSmallIntegerField(default=0),
        ),
    ]
