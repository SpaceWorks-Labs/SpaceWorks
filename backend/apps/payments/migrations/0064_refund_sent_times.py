from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("payments", "0063_provider_refund_reversal")]

    operations = [
        migrations.AddField(model_name="refund", name=name,
                            field=models.DateTimeField(editable=False, null=True))
        for name in ("first_sent_at", "last_sent_at", "not_found_at")
    ]
