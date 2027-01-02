from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("accounts", "0072_usermfa_failure_hold")]

    operations = [
        # Decision 2240: an invitation carries the inviter's unit and grouping limits.
        migrations.AddField("staffinvitation", "limits_snapshot", models.JSONField(default=dict, db_default={})),
    ]
