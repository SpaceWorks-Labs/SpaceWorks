from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("notifications", "0012_browser_firebase_registration")]
    operations = [migrations.AddField(model_name="notificationpreference", name="event_overrides",
                                     field=models.JSONField(default=dict, blank=True))]
