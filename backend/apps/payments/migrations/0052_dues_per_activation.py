from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("payments", "0051_ledgerentry_plural")]

    operations = [
        migrations.RemoveConstraint("payment", "payment_one_per_subject"),
        migrations.AddConstraint(
            "payment",
            models.UniqueConstraint(
                fields=["makerspace", "subject_type", "subject_id"],
                condition=~models.Q(subject_type="makerspace_membership"),
                name="payment_one_per_subject",
            ),
        ),
        migrations.AddConstraint(
            "payment",
            models.UniqueConstraint(
                fields=["makerspace", "subject_id"],
                condition=models.Q(subject_type="makerspace_membership", status="pending"),
                name="payment_one_pending_dues",
            ),
        ),
    ]
