"""Post-commit, best-effort retention for staged encrypted import archives."""

import logging
from pathlib import Path

from django.db import transaction
from apps.operations.sweep_isolation import note_failure


logger = logging.getLogger(__name__)


def schedule_import_archive_unlink(path, job_id):
    if not path:
        return
    if str(path).startswith(("cloud-stage:", "cloud-upload:")):
        from apps.backup.managed.staging import retire_owner
        # Durable retirement is in the same transaction as clearing the locator.
        retire_owner(job_id)
        return

    def unlink():
        for candidate in (path, f"{path}.rows.age", f"{path}.rows.age.part"):
            try:
                Path(candidate).unlink(missing_ok=True)
            except Exception as exc:
                note_failure("tenant_migration.schedule_import_archive_unlink", exc)
                logger.exception(
                    "tenant_import_archive_unlink_failed",
                    extra={"job_id": str(job_id), "archive_path": str(candidate)},
                )

    # A crash after the database commit but before this callback leaves a repairable
    # orphan file discoverable from retention logs, never a rolled-back row naming a
    # file that was prematurely deleted.
    transaction.on_commit(unlink)
