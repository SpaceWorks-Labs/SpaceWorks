"""B04-F6: a voided project entry fee can be raised again when the project is promoted back.

Same shape as 0061: the voided charge keeps generation 0, the replacement takes the next one.
"""
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("payments", "0061_booking_charge_generation")]

    operations = [
        migrations.RemoveConstraint("payment", "payment_programme_generation_subject"),
        migrations.AddConstraint(
            "payment", models.CheckConstraint(
                condition=models.Q(programme_generation=0)
                | models.Q(subject_type__in=("team_registration", "event_deposit", "booking", "submission_fee")),
                name="payment_programme_generation_subject",
            ),
        ),
    ]
