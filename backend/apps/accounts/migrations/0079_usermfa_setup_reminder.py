from django.db import migrations, models


class Migration(migrations.Migration):
    """A superadmin recovered on the server is reminded to set up a second step again (decision 2323)."""

    dependencies = [("accounts", "0078_rollback_defaults")]

    operations = [
        migrations.AddField("usermfa", "setup_reminder", models.BooleanField(db_default=False, default=False)),
    ]
