from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("integrations", "0064_whatsapp_binding_feature")]

    operations = [
        migrations.AddField(
            model_name="notificationenvelope",
            name="written_for",
            field=models.CharField(blank=True, choices=[("recipient", "recipient"), ("staff", "staff")],
                                   db_default="", default="", max_length=9),
        ),
    ]
