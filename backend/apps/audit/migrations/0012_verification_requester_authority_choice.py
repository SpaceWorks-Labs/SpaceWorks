"""Name the outcome the worker already records when the requester loses audit access."""
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("audit", "0011_venue_fee_payment_index")]
    operations = [
        migrations.AlterField(
            model_name="auditverificationrunevent",
            name="failure_code",
            field=models.CharField(blank=True, choices=[
                ("", "None"),
                ("anchor_retry_exhausted", "Anchor retry exhausted"),
                ("verification_unavailable", "Verification unavailable"),
                ("verification_bounds_exceeded", "Bounds exceeded"),
                ("database_retry_exhausted", "Database retry exhausted"),
                ("task_error", "Task error"),
                ("soft_time_limit", "Soft time limit"),
                ("stale_run", "Stale run"),
                ("requester_authority_changed", "Requester lost access"),
            ], default="", max_length=32),
        ),
    ]
