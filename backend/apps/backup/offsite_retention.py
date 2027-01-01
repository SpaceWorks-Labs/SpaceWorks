"""Per-destination retention for verified offsite copies.

Each destination keeps copies for its own `retention_days`, independent of the
primary store, because a cheap cold target may keep more. One rule overrides the
window: the newest verified deployment copy, and the newest verified copy of each
tenant's run-produced archive, are never pruned from a destination. If backups stop
running, retention must not quietly empty the only offsite copy left. A `suspect` copy
(failed its last re-read) is pruned by the same rule and never counts as the newer copy.
A copy of a backup with files missing never replaces a copy of a complete one (decision 2459).
"""
from apps.operations.cloud_jobs import bounded


import logging
from datetime import timedelta

from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from apps.audit import services as audit
from apps.backup import offsite_client
from apps.backup.models import BackupArchive, BackupDestinationUpload


logger = logging.getLogger(__name__)
HELD = (BackupDestinationUpload.State.BYTES_VERIFIED, BackupDestinationUpload.State.SUSPECT)


def prune_offsite_copies(limit=100):
    now = timezone.now()
    verified = BackupDestinationUpload.objects.filter(state=BackupDestinationUpload.State.BYTES_VERIFIED)
    held = BackupDestinationUpload.objects.filter(state__in=HELD)
    retired = held.filter(destination__retired_at__isnull=False).order_by("pk")[:bounded.limit(limit)]
    for row in bounded.page(retired, "offsite-orphans"):
        held.filter(pk=row.pk).update(
            state=BackupDestinationUpload.State.ABANDONED,
            last_error_code="destination_retired", updated_at=now,
        )
    newer = verified.filter(
        destination_id=OuterRef("destination_id"), scope_snapshot=OuterRef("scope_snapshot"),
    ).filter(
        Q(makerspace_id_snapshot=OuterRef("makerspace_id_snapshot"))
        | Q(makerspace_id_snapshot__isnull=True, scope_snapshot=BackupArchive.Scope.DEPLOYMENT)
    ).filter(
        Q(archive_completed_at_snapshot__gt=OuterRef("archive_completed_at_snapshot"))
        | Q(archive_completed_at_snapshot=OuterRef("archive_completed_at_snapshot"), pk__gt=OuterRef("pk"))
    )
    rows = (
        held.filter(Exists(newer.filter(files_missing_snapshot=0)) | (Q(files_missing_snapshot__gt=0) & Exists(newer)),
                    expires_at__lte=now, next_attempt_at__lte=now,
                        destination__retired_at__isnull=True)
        .select_related("destination").order_by("pk")[:bounded.limit(limit)]
    )
    pruned = 0
    for row in bounded.page(rows, "offsite-retention"):
        pruned += _prune_if_redundant(row, now)
    return pruned


@transaction.atomic
def _prune_if_redundant(candidate, now):
    # Hold a newer verified witness through deletion. Reverification locks the
    # same row before it can invalidate the proof that a newer copy exists.
    verified = BackupDestinationUpload.objects.filter(state=BackupDestinationUpload.State.BYTES_VERIFIED)
    siblings = verified.filter(
        destination_id=candidate.destination_id,
        scope_snapshot=candidate.scope_snapshot,
        makerspace_id_snapshot=candidate.makerspace_id_snapshot,
    ).filter(
        Q(archive_completed_at_snapshot__gt=candidate.archive_completed_at_snapshot)
        | Q(archive_completed_at_snapshot=candidate.archive_completed_at_snapshot, pk__gt=candidate.pk)
    )
    if not candidate.files_missing_snapshot:
        siblings = siblings.filter(files_missing_snapshot=0)
    held = BackupDestinationUpload.objects.filter(state__in=HELD)
    locked = held.select_for_update(of=("self",), skip_locked=True)
    if siblings.select_for_update(skip_locked=True).order_by("pk").first() is None:
        return False
    row = locked.select_related("destination").filter(
        pk=candidate.pk, expires_at__lte=now, next_attempt_at__lte=now,
        destination__retired_at__isnull=True,
    ).first()
    if row is None:
        return False
    destination = row.destination
    try:
        s3 = offsite_client.destination_client(destination)
        offsite_client.delete_remote(s3, destination.bucket, row.remote_locator)
    except offsite_client.OffsiteDestinationError as exc:
        held.filter(pk=row.pk).update(
            last_error_code=exc.code[:64], next_attempt_at=now + timedelta(hours=6),
        )
        logger.warning(
            "backup_offsite_prune_failed",
            extra={"upload_id": row.pk, "destination_id": destination.pk, "error_code": exc.code},
        )
        return False
    return _mark_deleted(row.pk)


@transaction.atomic
def _mark_deleted(upload_id):
    row = BackupDestinationUpload.objects.select_for_update().get(pk=upload_id)
    if row.state not in HELD:
        return False
    row.state = BackupDestinationUpload.State.DELETED
    row.deleted_at = timezone.now()
    row.last_error_code = ""
    row.save(update_fields=("state", "deleted_at", "last_error_code", "updated_at"))
    audit.record(
        None,
        "backup.offsite_copy_pruned",
        target=row,
        meta={
            "destination_id": row.destination_id,
            "archive_id": str(row.archive_id_snapshot),
            "scope": row.scope_snapshot,
        },
    )
    return True


def offsite_status_for(archive):
    """Per-destination copy state for one archive, for the archive serializer."""
    if archive.scope != BackupArchive.Scope.DEPLOYMENT and archive.backup_run_id is None:
        return []
    return [
        {"destination": name, "state": state, "verified_at": verified_at}
        for name, state, verified_at in BackupDestinationUpload.objects.filter(
            archive_id_snapshot=archive.pk
        ).order_by("destination__name").values_list(
            "destination__name", "state", "verified_at"
        )
    ]
