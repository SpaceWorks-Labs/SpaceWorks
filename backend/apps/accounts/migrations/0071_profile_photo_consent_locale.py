from django.db import migrations, models


class Migration(migrations.Migration):
    """Decision 2099 (line-web-03-r2 F3): record the language the profile-photo consent text was shown in."""

    dependencies = [("accounts", "0070_staff_invitation_email_hmac")]

    operations = [
        migrations.AddField(
            model_name="accountprofilephoto",
            name="consent_locale",
            field=models.CharField(blank=True, default="", db_default="", max_length=16),
        ),
    ]
