"""An abort receipt speaks for the archive, not for one import (backend-B07-r3 F1).

The old server opens its space again on the strength of the receipt, so no copy of that archive may
go live here afterwards: not the paired import, not a file handed over by hand, not a second import.
Signing and every way to go live take one lock on the archive's digest. Whoever comes second sees
what the first one committed. The lock is always taken before any row lock.
"""

import hashlib

from django.db import connection
from django.utils.translation import gettext

from . import target_state
from .models_import_job import TenantImportJob
from .models_protocol import MigrationReceipt
from .protocol_errors import TransitionConflictError

# Distinct from the source gate (734310) and import run (734311) locks.
ARCHIVE_LOCK_NAMESPACE = 734_319
Status = TenantImportJob.Status


class ArchiveAbortedError(TransitionConflictError):
    code = "archive_aborted"

    def __init__(self):
        super().__init__(gettext(
            "This server signed that this archive never goes live here, so the old server could open the space "
            "again. Changes made there since are not in this file. Export the space again and import the new file."))


def lock_archive(digest):
    """Hold the archive until the surrounding transaction ends."""
    if not connection.in_atomic_block:
        raise RuntimeError("lock_archive needs a transaction.")
    key = int.from_bytes(hashlib.sha256(digest.lower().encode("ascii")).digest()[:4], "big") & 0x7FFFFFFF
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(%s, %s)", [ARCHIVE_LOCK_NAMESPACE, key])


def refuse_aborted_archive(digest):
    if MigrationReceipt.objects.filter(
        archive_digest=digest.lower(), operation=MigrationReceipt.Operation.TARGET_ABORT, issued_here=True,
    ).exists():
        raise ArchiveAbortedError()


def require_no_other_copy(pairing):
    """Refuse to sign while another copy is live or on its way.

    A copy that only waits in the importing state does not block: once the receipt exists, nothing
    can activate it any more. Blocking would leave the operator without a way to undo the move.
    """
    copies = TenantImportJob.objects.filter(
        source_archive_digest=pairing.archive_digest).exclude(pk=pairing.migration_id)
    if copies.filter(
        run_request__offline=True, status__in=(Status.MATERIALIZING, Status.FINALIZING),
    ).exists():
        raise TransitionConflictError(gettext(
            "Another import of this archive is running now. Wait until it has finished or failed, then try again."))
    if copies.filter(target_makerspace__isnull=False).exclude(
        target_makerspace__lifecycle_state__in=(target_state.IMPORTING, target_state.ABORTED),
    ).exists():
        raise TransitionConflictError(gettext(
            "Another space from this archive exists on this server and could be opened again. "
            "Archive it and delete it for good, then try again."))
