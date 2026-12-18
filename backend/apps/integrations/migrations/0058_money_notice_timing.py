from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("integrations", "0057_authority_template_stream")]
    operations = [migrations.AddField(model_name="notificationtimingpolicy", name="event_options",
                                     field=models.JSONField(default=dict, blank=True))]
