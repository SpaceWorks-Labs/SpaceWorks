"""Per-destination retention for verified offsite copies.

Each destination keeps copies for its own `retention_days`, independent of the
primary store, because a cheap cold target may keep more. One rule overrides the
window: the newest verified deployment copy, and the newest verified copy of each
tenant's run-produced archive, are never pruned from a destination. If backups stop
running, retention must not quietly empty the only offsite copy left. A `suspect` copy
(failed its last re-read) is pruned by the same rule and never counts as the newer copy.
A copy of a backup with files missing does not replace a copy of a complete one (decision 2459),
for `LAST_COMPLETE_DAYS` beyond its expiry at most (decision 2467, see `retention`). Copies of a deleted space are
not protected: each ends with its retention, and that many days after the purge at the latest.
"""
from apps.operations.cloud_jobs import bounded


import logging
from datetime import timedelta

from django.db import transaction
from django.db.models import Count, Exists, F, OuterRef, Q
from django.utils import timezone

from apps.audit import services as audit
from apps.audit.models import AuditLog
from apps.backup import offsite_client
from apps.backup.models import BackupArchive, BackupDestinationUpload
from apps.backup.retention import LAST_COMPLETE_DAYS, extra_days_over
from apps.makerspaces.models import Makerspace


logger = logging.getLogger(__name__)
HELD = (BackupDestinationUpload.State.BYTES_VERIFIED, BackupDestinationUpload.State.SUSPECT)


def _space_deleted():
    return Q(scope_snapshot=BackupArchive.Scope.MAKERSPACE) & ~Exists(
        Makerspace.objects.filter(pk=OuterRef("makerspace_id_snapshot")))


def newer_copies():
    """The verified copies at the same destination that are newer than the outer one."""
    return BackupDestinationUpload.objects.filter(
        state=BackupDestinationUpload.State.BYTES_VERIFIED,
        destination_id=OuterRef("destination_id"), scope_snapshot=OuterRef("scope_snapshot"),
    ).filter(
        Q(makerspace_id_snapshot=OuterRef("makerspace_id_snapshot"))
        | Q(makerspace_id_snapshot__isnull=True, scope_snapshot=BackupArchive.Scope.DEPLOYMENT)
    ).filter(
        Q(archive_completed_at_snapshot__gt=OuterRef("archive_completed_at_snapshot"))
        | Q(archive_completed_at_snapshot=OuterRef("archive_completed_at_snapshot"), pk__gt=OuterRef("pk"))
    )


def newer_copies_of(copy):
    return BackupDestinationUpload.objects.filter(
        state=BackupDestinationUpload.State.BYTES_VERIFIED,
        destination_id=copy.destination_id,
        scope_snapshot=copy.scope_snapshot,
        makerspace_id_snapshot=copy.makerspace_id_snapshot,
    ).filter(
        Q(archive_completed_at_snapshot__gt=copy.archive_completed_at_snapshot)
        | Q(archive_completed_at_snapshot=copy.archive_completed_at_snapshot, pk__gt=copy.pk)
    )


def last_complete_copies():
    """The newest complete copy per destination and platform/space whose later ones all lack files."""
    newer = newer_copies()
    return BackupDestinationUpload.objects.filter(
        Exists(newer), ~Exists(newer.filter(files_missing_snapshot=0)),
        state__in=HELD, files_missing_snapshot=0, destination__retired_at__isnull=True,
    ).exclude(_space_deleted())


def copies_out_of_reach(space):
    """Copies with data of this space, whole-server ones too, at retired destinations: only the operator can delete them."""
    whole_server = Q(scope_snapshot=BackupArchive.Scope.DEPLOYMENT, archive_completed_at_snapshot__gte=space.created_at)
    return list(BackupDestinationUpload.objects.filter(
        Q(makerspace_id_snapshot=space.pk) | whole_server,
        destination__retired_at__isnull=False, uploaded_at__isnull=False,
    ).exclude(state=BackupDestinationUpload.State.DELETED).order_by("destination__name").values(
        "destination__name").annotate(copies=Count("pk")).values("copies", destination_name=F("destination__name")))


def _limit_copies_of_deleted_spaces(now):
    """A destination may keep copies for years; those of a deleted space end LAST_COMPLETE_DAYS after its purge."""
    rows = BackupDestinationUpload.objects.filter(_space_deleted(), expires_at__gt=now).exclude(
        state=BackupDestinationUpload.State.DELETED)
    for space_id in list(rows.order_by().values_list("makerspace_id_snapshot", flat=True).distinct()):
        purged_at = AuditLog.objects.filter(
            action="makerspace.purged", meta__makerspace_id=space_id,
        ).order_by("-created_at").values_list("created_at", flat=True).first()
        end = (purged_at or now) + timedelta(days=LAST_COMPLETE_DAYS)  # no entry: counted from the first look
        rows.filter(makerspace_id_snapshot=space_id, expires_at__gt=end).update(expires_at=end)


def prune_offsite_copies(limit=100):
    now = timezone.now()
    _limit_copies_of_deleted_spaces(now)
    held = BackupDestinationUpload.objects.filter(state__in=HELD)
    retired = held.filter(destination__retired_at__isnull=False).order_by("pk")[:bounded.limit(limit)]
    for row in bounded.page(retired, "offsite-orphans"):
        held.filter(pk=row.pk).update(
            state=BackupDestinationUpload.State.ABANDONED,
            last_error_code="destination_retired", updated_at=now,
        )
    newer = newer_copies()
    lacking_will_do = Q(files_missing_snapshot__gt=0) | Q(pk__in=extra_days_over(last_complete_copies(), now))
    rows = (
        held.filter(_space_deleted() | Exists(newer.filter(files_missing_snapshot=0)) | (lacking_will_do & Exists(newer)),
                    expires_at__lte=now, next_attempt_at__lte=now, destination__retired_at__isnull=True)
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
    siblings = newer_copies_of(candidate)
    if not candidate.files_missing_snapshot and not extra_days_over(
            BackupDestinationUpload.objects.filter(pk=candidate.pk), now):
        siblings = siblings.filter(files_missing_snapshot=0)
    held = BackupDestinationUpload.objects.filter(state__in=HELD)
    locked = held.select_for_update(of=("self",), skip_locked=True)
    space_deleted = (candidate.scope_snapshot == BackupArchive.Scope.MAKERSPACE
                     and not Makerspace.objects.filter(pk=candidate.makerspace_id_snapshot).exists())
    if not space_deleted and siblings.select_for_update(skip_locked=True).order_by("pk").first() is None:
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
