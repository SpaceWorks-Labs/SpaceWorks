"""An encrypted note is longer than the note: 255 characters was too little room for one above about 150.

varchar to text changes no row and reads none. The way back is written here because Django's own would
cast, and a cast cuts a long value to 255 characters without a word: this one refuses instead.
"""
from django.db import migrations, models

FORWARD = "ALTER TABLE machines_machineusageentry ALTER COLUMN note TYPE text;"
REVERSE = "ALTER TABLE machines_machineusageentry ALTER COLUMN note TYPE varchar(255);"


class Migration(migrations.Migration):
    dependencies = [("machines", "0051_usage_entry_backfill")]
    operations = [migrations.SeparateDatabaseAndState(
        database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
        state_operations=[migrations.AlterField(
            model_name="machineusageentry", name="note", field=models.TextField(blank=True, max_length=255))],
    )]
