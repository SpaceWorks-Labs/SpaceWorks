from django.db import migrations, models
import apps.integrations.operational_notice_settings


class Migration(migrations.Migration):
    dependencies = [("integrations", "0058_money_notice_timing")]
    operations = [migrations.AddField(model_name="platformemailsettings", name="operational_notices",
        field=models.JSONField(default=dict, blank=True,
            validators=[apps.integrations.operational_notice_settings.validate]))]
