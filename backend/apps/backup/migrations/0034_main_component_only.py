"""P1b (owner decision #110): a deployment archive has one platform-readable component.

Protocol v2 removed sovereign slices, so the artifact ledger's `slice` component
kind can never be written again. The check constraint now admits only the main
component with no tenant snapshot.

A 0.9.3 server may hold `slice` records. A slice is a file inside the one encrypted archive, not a stored
object of its own, so removing its record changes no backup file and the archive still expires as a whole.
Reversing does not bring the records back: going back to 0.9.3 restores the database from before the update.
"""

import logging

from django.db import migrations, models

logger = logging.getLogger(__name__)
TABLE = "backup_backupartifactcomponent"


def remove_slice_records(apps, schema_editor):
    with schema_editor.connection.cursor() as cursor:
        # The ledger refuses every delete; only this one step may pass.
        cursor.execute(f"ALTER TABLE {TABLE} DISABLE TRIGGER backup_artifact_component_lifecycle")
        cursor.execute(f"DELETE FROM {TABLE} WHERE kind <> 'main'")
        removed = cursor.rowcount
        cursor.execute(f"ALTER TABLE {TABLE} ENABLE TRIGGER backup_artifact_component_lifecycle")
    if removed:
        logger.warning("Removed %s per-space part record(s) from the backup ledger; no file was changed.", removed)


class Migration(migrations.Migration):
    dependencies = [("backup", "0033_retire_backup_module")]

    operations = [
        migrations.RunPython(remove_slice_records, migrations.RunPython.noop),
        migrations.RemoveConstraint(
            model_name="backupartifactcomponent",
            name="backup_component_kind_matches_tenant",
        ),
        migrations.AlterField(
            model_name="backupartifactcomponent",
            name="kind",
            field=models.CharField(choices=[("main", "Readable main")], max_length=8),
        ),
        migrations.AddConstraint(
            model_name="backupartifactcomponent",
            constraint=models.CheckConstraint(
                condition=models.Q(kind="main", makerspace_id_snapshot__isnull=True),
                name="backup_component_main_only",
            ),
        ),
    ]
