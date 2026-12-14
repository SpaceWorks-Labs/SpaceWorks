from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("hardware_requests", "0033_submission_idempotency")]

    operations = [
        migrations.AddField(
            model_name="hardwarerequest",
            name="return_reminder_retry_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
