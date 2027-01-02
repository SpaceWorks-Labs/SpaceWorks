from django.db import migrations, models

KINDS = ("new_device", "password_changed", "mfa_changed", "lockout", "email_changed")


class Migration(migrations.Migration):
    dependencies = [("accounts", "0073_staff_invitation_limits")]

    operations = [
        # Decision 2263d: the alert sent to the address an account had before it was changed.
        migrations.AddField("securityalert", "previous_email",
                            models.EmailField(blank=True, default="", db_default="", editable=False, max_length=254)),
        migrations.AlterField("securityalert", "kind",
                              models.CharField(choices=[(value, value) for value in KINDS], max_length=24)),
        migrations.RemoveConstraint("securityalert", "security_alert_kind_known"),
        migrations.AddConstraint("securityalert", models.CheckConstraint(
            condition=models.Q(("kind__in", KINDS)), name="security_alert_kind_known")),
    ]
