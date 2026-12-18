from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("payments", "0058_loan_pickup_refund_reason")]
    operations = [
        migrations.AddField("refund", "dispatch_requested", models.BooleanField(default=False, editable=False)),
        migrations.AddField("refund", "dispatch_attempted_at", models.DateTimeField(null=True, editable=False)),
    ]
