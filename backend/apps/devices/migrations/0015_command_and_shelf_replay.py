from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("devices", "0014_offline_decision_intent")]

    operations = [
        migrations.AddField("adaptercommand", "submission_key",
                            models.CharField(blank=True, db_index=True, default="", max_length=64)),
        migrations.AddField("shelfcheck", "submission_key",
                            models.CharField(blank=True, db_index=True, default="", max_length=64)),
    ]
