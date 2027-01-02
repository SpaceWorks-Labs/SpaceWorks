from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("managed_hosting", "0006_platform_limit_defaults")]
    operations = [
        migrations.AddField("hostinginvoice", "billing_contact_ids", models.JSONField(blank=True, default=list)),
        migrations.AddField("platformhostingbillingsettings", "notice_templates", models.JSONField(blank=True, default=dict)),
    ]
