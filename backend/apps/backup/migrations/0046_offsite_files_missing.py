from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("backup", "0045_rollback_defaults")]

    operations = [
        migrations.AddField(
            model_name="backupdestinationupload",
            name="files_missing_snapshot",
            field=models.PositiveIntegerField(db_default=0, default=0),
        ),
    ]
