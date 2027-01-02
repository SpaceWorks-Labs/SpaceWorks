from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("events", "0105_venue_fee_attempts")]

    operations = [
        migrations.AddField(
            model_name="eventcheckinevent",
            name="intent_sha256",
            field=models.CharField(max_length=64, blank=True, default="", db_default="", editable=False),
        ),
    ]
