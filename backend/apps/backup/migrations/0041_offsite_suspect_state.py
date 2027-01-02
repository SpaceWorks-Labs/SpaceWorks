from django.db import migrations, models


class Migration(migrations.Migration):
    """B16 F5: a copy that failed a re-read with no primary left is kept and re-checked."""

    dependencies = [("backup", "0040_space_restore_insert_guards")]

    operations = [
        migrations.AlterField(
            model_name="backupdestinationupload",
            name="state",
            field=models.CharField(
                choices=[
                    ("pending", "Pending upload"),
                    ("uploading", "Uploading"),
                    ("bytes_verified", "Bytes verified"),
                    ("suspect", "Failed its last check"),
                    ("abandoned", "Abandoned (source no longer available)"),
                    ("deleted", "Deleted by retention"),
                ],
                default="pending",
                max_length=24,
            ),
        ),
    ]
