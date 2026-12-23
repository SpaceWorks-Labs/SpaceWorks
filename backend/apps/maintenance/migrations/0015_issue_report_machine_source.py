"""Decision 2139 (persona-fx-machines F12): an active member reports a machine they did not use.

Choices only: no column, constraint or data change."""
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [("maintenance", "0014_maintenance_document_metadata")]

    operations = [
        migrations.AlterField(
            model_name="issuereport",
            name="source",
            field=models.CharField(choices=[("loan", "Loan"), ("booking", "Booking"), ("machine_job", "Machine job"),
                                            ("session", "Machine session"), ("machine", "Machine (member report)"),
                                            ("staff", "Staff")], max_length=12),
        ),
    ]
