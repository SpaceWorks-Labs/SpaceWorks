from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("notifications", "0013_event_preferences")]
    operations = [migrations.AddField(model_name="notificationpreference", name="quiet_hours",
        field=models.JSONField(default=dict, blank=True))]
