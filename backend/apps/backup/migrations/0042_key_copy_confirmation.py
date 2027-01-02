from django.db import migrations, models


class Migration(migrations.Migration):
    """Decision 2248: remember that an operator copied the current key files off the server."""

    dependencies = [("backup", "0041_offsite_suspect_state")]

    operations = [
        migrations.AddField(
            model_name="platformbackupsettings", name="key_copy_confirmed_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="platformbackupsettings", name="key_copy_confirmed_keys",
            field=models.JSONField(blank=True, null=True),
        ),
    ]
