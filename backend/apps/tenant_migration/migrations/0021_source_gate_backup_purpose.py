"""A one-space backup closes the space under its own name (aud-security r3 R2). Choices only, no table change."""
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("tenant_migration", "0020_aborted_import_people")]
    operations = [
        migrations.AlterField(
            model_name="sourcemigrationgate",
            name="purpose",
            field=models.CharField(choices=[
                ("migration", "Tenant migration"), ("copy_capture", "Tenant exit copy capture"),
                ("backup", "One-space backup"),
            ], default="migration", max_length=24),
        ),
    ]
