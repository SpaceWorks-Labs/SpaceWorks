from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("integrations", "0062_reminder_routing_wording")]

    operations = [
        migrations.AddField(
            model_name="notificationdeliverylog",
            name="quota_reserved_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
