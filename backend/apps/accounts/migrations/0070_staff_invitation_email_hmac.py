from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("accounts", "0069_restore_legacy_staff_authority")]

    operations = [
        migrations.AddField(
            model_name="staffinvitation",
            name="email_hmac",
            field=models.CharField(blank=True, db_index=True, default="", db_default="", max_length=64),
        ),
        migrations.AddConstraint(
            model_name="staffinvitation",
            constraint=models.UniqueConstraint(
                fields=["makerspace", "email_hmac"],
                condition=models.Q(account__isnull=True, accepted_at__isnull=True, revoked_at__isnull=True)
                & ~models.Q(email_hmac=""),
                name="uniq_open_staff_invite_email",
            ),
        ),
    ]
