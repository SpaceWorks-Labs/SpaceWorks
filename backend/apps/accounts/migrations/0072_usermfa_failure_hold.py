from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("accounts", "0071_profile_photo_consent_locale")]

    operations = [
        migrations.AddField(
            model_name="usermfa",
            name="failed_attempts",
            field=models.PositiveSmallIntegerField(default=0),
        ),
        migrations.AddField(
            model_name="usermfa",
            name="held_until",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
