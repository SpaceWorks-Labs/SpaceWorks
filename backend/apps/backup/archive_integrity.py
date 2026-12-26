"""Before retention deletes a backup, the one that replaces it must still read back.

An ``available`` row says a backup WAS good. Its stored bytes can be lost or damaged
later, and then deleting the older one would leave nothing to restore (decision 2202).
"""

import logging

from django.db import transaction
from django.utils.translation import gettext

from apps.audit import services as audit
from apps.backup import storage
from apps.backup.models import BackupArchive
from apps.backup.retention import replacements
from apps.core.lock_order import lock_makerspaces

logger = logging.getLogger(__name__)
INTACT, DAMAGED, UNKNOWN = "intact", "damaged", "unknown"


def replacement_is_intact(archive, checked):
    """True once a backup that replaces ``archive`` was read back whole.

    ``checked`` ({pk: result}) is shared by one purge run, so each backup is read once.
    A damaged one no longer counts and the next newest is tried. When the storage does not
    answer nothing is decided, and the old backup simply stays until the next run.
    """
    for candidate in replacements(archive):
        if candidate.pk not in checked:
            checked[candidate.pk] = _read_back(candidate)
            if checked[candidate.pk] == DAMAGED:
                mark_damaged(candidate)
        if checked[candidate.pk] == INTACT:
            return True
        if checked[candidate.pk] == UNKNOWN:
            return False
    return False


def _read_back(archive):
    result = _read_once(archive)
    # A second reading, because one cut-off download must not condemn a backup.
    return _read_once(archive) if result == DAMAGED else result


def _read_once(archive):
    try:
        storage.stream_verify(archive.object_key, expected_size=archive.size_bytes,
                              expected_sha256=archive.archive_sha256)
    except storage.BackupVerificationError:
        return DAMAGED
    except storage.BackupStorageError as exc:
        response = getattr(exc.__cause__, "response", None) or {}
        missing = response.get("Error", {}).get("Code") in {"404", "NoSuchKey", "NotFound"}
        return DAMAGED if missing else UNKNOWN
    return INTACT


@transaction.atomic
def mark_damaged(archive):
    """Stop counting the backup as good, so the older one stays restorable, and alert the operator."""
    lock_makerspaces((archive.makerspace_id,), role="lock_only")
    changed = BackupArchive.objects.filter(pk=archive.pk, status=BackupArchive.Status.AVAILABLE).update(
        status=BackupArchive.Status.FAILED, staging_object_key=None,
        failure_detail=gettext("The stored file is missing or damaged, so this backup cannot be restored."))
    if not changed:
        return
    logger.critical("backup_archive_damaged", extra={"archive_id": str(archive.pk)})
    archive.refresh_from_db()
    audit.record(None, "backup.archive_failed", makerspace=archive.makerspace, target=archive,
                 meta={"scope": archive.scope})
    from apps.integrations.operation_failure_hooks import backup
    backup(archive)
