"""The files of rows that a restore removed: kept in a list until they are really deleted (aud-security r6 R2).

Once the row is gone, no page, retention job or account deletion finds its file, and the file can hold personal data.
So the list is saved with the restored rows, and it lives until every file of it is deleted or named again.
"""

import logging

from django.db import transaction
from django.db.models import Exists, F, OuterRef, Q
from django.utils import timezone

from .models import DeploymentRecoveryState, MakerspaceRestoreOperation as Op
from .space_restore_objects import delete_unreferenced, named_files

logger = logging.getLogger(__name__)
TRIES = 10  # restores looked at in one tick


def as_list(files):
    return [list(file) for file in sorted(files)]


def delete_files_of_removed_rows(op, uploaded=()):
    """Delete them, and ``uploaded`` ones whose row went meanwhile; remember what could not be deleted."""
    wanted, resting = named_files(op.makerspace_id)
    counts, failed = delete_unreferenced({tuple(file) for file in op.files_to_delete} | set(uploaded), wanted | resting)
    op.files_to_delete = as_list(failed)
    Op.objects.filter(pk=op.pk).update(files_to_delete=op.files_to_delete)
    return counts


def delete_what_was_left():
    """One restore a tick, passing over any that fails: one that is finished, or one that failed and was followed by a newer restore.

    A failed one without a newer restore is left alone: its files wait until the archived ones are back.
    """
    state = DeploymentRecoveryState.load()
    if state.mode != DeploymentRecoveryState.Mode.NORMAL or state.active_restore_id:
        return
    newer = Op.objects.filter(makerspace=OuterRef("makerspace"), applied_at__gt=OuterRef("applied_at"))
    waiting = Op.objects.exclude(files_to_delete=[]).filter(
        Q(stage=Op.Stage.COMPLETED) | Q(Exists(newer), stage=Op.Stage.FAILED),
    ).order_by(F("updated_at").asc(), "pk")
    for op in list(waiting[:TRIES]):
        try:
            with transaction.atomic():  # a database error must not reach the next one
                counts = delete_files_of_removed_rows(op)
        except Exception:  # its list stays as it is, and it is tried again after all others
            logger.exception("space_restore_left_files_failed", extra={"restore_id": str(op.pk)})
            Op.objects.filter(pk=op.pk).update(updated_at=timezone.now())
            continue
        op.save(update_fields=["updated_at"])  # the next tick takes another one first
        logger.info("space_restore_left_files", extra={"restore_id": str(op.pk), **counts})
        return
