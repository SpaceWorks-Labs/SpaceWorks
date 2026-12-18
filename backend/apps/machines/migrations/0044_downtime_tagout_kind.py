"""Lockout/tag-out: a downtime period may be a safety tag-out (kind=tagout)."""
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("machines", "0043_machine_type_setup")]

    operations = [
        migrations.AlterField(
            model_name="machinedowntime",
            name="kind",
            field=models.CharField(
                choices=[("maintenance", "Maintenance"), ("offline", "Offline"), ("tagout", "Tagged out")],
                max_length=16),
        ),
    ]
