from django.db import migrations, models


class Migration(migrations.Migration):
    """Decision 2099 (line-web-03-r3 F1): record the language the member-card photo consent text was shown in."""

    dependencies = [("makerspaces", "0171_storage_reservation_next_attempt")]

    operations = [
        migrations.AddField(
            model_name="membercard",
            name="photo_consent_locale",
            field=models.CharField(blank=True, default="", db_default="", max_length=16),
        ),
    ]
