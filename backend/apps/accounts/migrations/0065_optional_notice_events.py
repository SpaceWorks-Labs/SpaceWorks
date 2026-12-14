from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("accounts", "0064_security_alert_delivery")]
    operations = [migrations.AddField(model_name="user", name="optional_notice_events",
                                     field=models.JSONField(default=dict, db_default={}, blank=True))]
