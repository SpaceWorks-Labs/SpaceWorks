from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("events", "0104_pending_series_pass")]

    operations = [
        migrations.AddField("eventvenuefee", "charge_attempts", models.PositiveIntegerField(default=0)),
        migrations.AddField("eventvenuefee", "last_charge_error", models.CharField(blank=True, default="", max_length=64)),
        migrations.AddField("eventvenuefee", "charge_retry_blocked", models.BooleanField(default=False)),
    ]
