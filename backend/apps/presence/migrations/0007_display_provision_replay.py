from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("presence", "0006_display_settings_anthias")]

    operations = [
        migrations.AddField("displayscreen", "provision_key",
                            models.CharField(blank=True, db_index=True, default="", max_length=64)),
        migrations.AddField("displayscreen", "provision_payload", models.CharField(blank=True, default="", max_length=64)),
        migrations.AddField("displayscreen", "provision_token_digest",
                            models.CharField(blank=True, default="", max_length=64)),
    ]
