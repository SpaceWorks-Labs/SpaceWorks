from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("payments", "0053_capture_refund_balances")]

    operations = [
        migrations.AddField(
            model_name="donationpledge",
            name="idempotency_key",
            field=models.CharField(blank=True, default="", editable=False, max_length=64),
        ),
        migrations.AddField(
            model_name="donationpledge",
            name="request_fingerprint",
            field=models.CharField(blank=True, default="", editable=False, max_length=64),
        ),
        migrations.AddConstraint(
            model_name="donationpledge",
            constraint=models.UniqueConstraint(
                fields=("makerspace", "idempotency_key"),
                condition=~models.Q(idempotency_key=""),
                name="donation_pledge_idempotency_once",
            ),
        ),
    ]
