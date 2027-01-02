from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("integrations", "0063_room_delivery_quota_reserved_at")]

    operations = [
        migrations.RemoveConstraint(model_name="whatsapptemplate", name="uniq_whatsapp_template_binding"),
        migrations.AddConstraint(
            model_name="whatsapptemplate",
            constraint=models.UniqueConstraint(
                fields=("configuration", "event", "audience", "locale", "feature"),
                name="uniq_whatsapp_template_binding",
            ),
        ),
    ]
