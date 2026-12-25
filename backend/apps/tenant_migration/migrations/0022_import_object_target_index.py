from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("tenant_migration", "0021_source_gate_backup_purpose")]

    operations = [
        migrations.AddIndex(
            model_name="tenantimportobject",
            index=models.Index(fields=["bucket_kind", "target_key"], name="timport_obj_target_idx"),
        ),
    ]
