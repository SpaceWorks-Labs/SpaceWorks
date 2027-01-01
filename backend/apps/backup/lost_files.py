"""Files a record names that the store no longer has (decision 2459, corrected).

Every backup goes on without a file that is PROVEN gone: the store answered "no such object" for the final
and the staging key. The manifest lists it under ``storage.not_captured`` and the backup counts as complete
with files missing. A store that cannot be reached, a refused login, a wrong hash or an unreadable file
still fails the backup, and so does a loss too large to be a real one.

Read the number with ``files_missing``; nothing else should know the manifest's shape.
"""

import logging

from django.utils.translation import gettext_noop

from apps.backup import storage
from apps.backup.build_errors import BackupBuildError

logger = logging.getLogger(__name__)
NOT_CAPTURED = "not_captured"
#: Fewer lost files than this never stop a backup, unless nothing at all could be read.
TOO_MANY_FROM = 10
MOSTLY_GONE = gettext_noop(
    "The backup found that all or most files are not in the storage. This usually means a wrong bucket or "
    "wrong storage credentials. Check the storage settings and try again. Nothing was changed.")


def files_missing(manifest):
    """How many files this backup does not hold because the store no longer had them."""
    return len((manifest or {}).get("storage", {}).get(NOT_CAPTURED, ()))


def capture_what_is_there(root, object_keys, modes, capture, lost):
    """``capture_objects`` file by file into ``root``; those proven gone are added to ``lost``."""
    manifest = []
    for kind, files in object_keys.items():
        for key, facts in sorted(files.items()):
            try:
                manifest += capture(root, {kind: {key: facts}}, modes)
            except storage.BackupObjectMissing:
                lost.append({"bucket_kind": kind, "key": key, "reason": "not in the store"})
    if lost:
        logger.warning("backup_files_not_in_store", extra={"total": len(lost)})
    return manifest


def refuse_if_mostly_gone(manifest, lost):
    """All files gone, or more than half of them and at least ``TOO_MANY_FROM``: this backup fails."""
    held = sum(1 for item in manifest if item.get("retention_state") != "expired")
    if lost and (held == 0 or len(lost) >= TOO_MANY_FROM and len(lost) > held):
        raise BackupBuildError(MOSTLY_GONE)
