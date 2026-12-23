from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("tenant_migration", "0017_selfhost_move_export_attempt")]

    operations = [
        migrations.AddField(
            model_name="sourcemigrationgate",
            name="archive_records",
            field=models.JSONField(blank=True, default=list),
        ),
    ]
