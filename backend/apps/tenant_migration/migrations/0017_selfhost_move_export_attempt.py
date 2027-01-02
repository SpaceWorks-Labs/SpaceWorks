from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("tenant_migration", "0016_reopened_handoff_history")]

    operations = [
        migrations.AddField(
            model_name="selfhostmoverequest",
            name="export_attempt",
            field=models.UUIDField(blank=True, editable=False, null=True),
        ),
    ]
