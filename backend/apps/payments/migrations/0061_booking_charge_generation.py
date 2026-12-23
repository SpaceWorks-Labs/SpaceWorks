"""Decision 2186: a moved booking replaces its unpaid charge at the next generation.

The cancelled charge keeps its generation, so a late capture on it can never collide with the
replacement under `payment_one_per_subject`.

Not reversible once used: after one booking has been re-priced, the old constraint refuses that row
and the rollback stops part way. Restore the pre-upgrade backup instead; do not delete payments.
"""
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("payments", "0060_recover_legacy_refunds")]

    operations = [
        migrations.RemoveConstraint("payment", "payment_programme_generation_subject"),
        migrations.AddConstraint(
            "payment", models.CheckConstraint(
                condition=models.Q(programme_generation=0)
                | models.Q(subject_type__in=("team_registration", "event_deposit", "booking")),
                name="payment_programme_generation_subject",
            ),
        ),
    ]
