from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [("tenant_migration", "0023_rollback_defaults")]

    operations = [
        migrations.AddField(
            model_name="selfhostmoverequest",
            name="heartbeat_at",
            field=models.DateTimeField(blank=True, editable=False, null=True),
        ),
    ]
