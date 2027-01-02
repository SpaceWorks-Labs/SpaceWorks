from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("events", "0101_machine_event_link_booking")]

    operations = [
        migrations.RemoveConstraint("eventregistration", "uniq_event_registration_email"),
        migrations.RemoveConstraint("eventregistration", "uniq_event_registration_email_hash"),
        migrations.AddConstraint(
            "eventregistration",
            models.UniqueConstraint(
                fields=["event", "email"], condition=~models.Q(status="cancelled"),
                name="uniq_event_registration_email",
            ),
        ),
        migrations.AddConstraint(
            "eventregistration",
            models.UniqueConstraint(
                fields=["event", "email_hash_generation", "email_exact_hash"],
                condition=models.Q(email_hash_generation__isnull=False, email_exact_hash__isnull=False)
                & ~models.Q(status="cancelled"),
                name="uniq_event_registration_email_hash",
            ),
        ),
    ]
