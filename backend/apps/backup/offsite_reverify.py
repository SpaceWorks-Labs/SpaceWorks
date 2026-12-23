"""Periodic re-verification of offsite copies -- the identity-free half of a restore drill.

A copy verified once can still rot, be truncated or be replaced on a cold target. This
re-reads verified copies older than `REVERIFY_AFTER` and compares them with the journal
digest again. A mismatch is not repaired silently: it is logged critical and audited, and
the row returns to `pending` so the push uploads a fresh copy. When the primary archive is
gone there is nothing to upload, so the row becomes `suspect` and is read again later. A
transport or access failure (a rotated key, an edited policy, cold storage) says nothing
about the bytes: it records its code and defers another attempt.

This does NOT prove an archive restores -- that needs the platform `age` identity, which
lives only on the host.
"""
from apps.operations.cloud_jobs import bounded


import logging
from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.audit import services as audit
from apps.backup import offsite_client
from apps.backup.models import BackupArchive, BackupDestinationUpload
from apps.backup.retention import is_usable


logger = logging.getLogger(__name__)
REVERIFY_AFTER = timedelta(days=30)
RETRY_AFTER = timedelta(hours=6)
CORRUPT_CODES = {"digest_mismatch", "NoSuchKey", "s3_NoSuchKey", "s3_NotFound", "s3_404"}
State = BackupDestinationUpload.State


def reverify_offsite_copies(limit=5):
    now = timezone.now()
    copies = BackupDestinationUpload.objects.filter(state__in=(State.BYTES_VERIFIED, State.SUSPECT))
    rows = (
        copies.select_related("destination").filter(
            Q(verified_at__lte=now - REVERIFY_AFTER) | Q(state=State.SUSPECT), next_attempt_at__lte=now,
            destination__enabled=True,
            destination__retired_at__isnull=True,
        )
        .order_by("next_attempt_at", "pk")[:bounded.limit(limit)]
    )
    checked = 0
    for row in bounded.page(rows, "offsite-reverify"):
        destination = row.destination
        try:
            s3 = offsite_client.destination_client(destination)
            size, sha256 = offsite_client.read_back(
                s3, destination.bucket, row.remote_locator,
                expected_size=row.expected_size_bytes, expected_sha256=row.expected_sha256,
            )
        except offsite_client.OffsiteDestinationError as exc:
            if exc.code in CORRUPT_CODES:
                _requeue(row.pk, exc.code)
            else:
                copies.filter(pk=row.pk).update(
                    last_error_code=exc.code[:64], next_attempt_at=now + RETRY_AFTER,
                )
            continue
        copies.filter(pk=row.pk).update(
            state=State.BYTES_VERIFIED, verified_at=timezone.now(), verified_size_bytes=size,
            verified_sha256=sha256, last_error_code="")
        checked += 1
    return checked


@transaction.atomic
def _requeue(upload_id, code):
    row = BackupDestinationUpload.objects.select_for_update().get(pk=upload_id)
    if row.state not in (State.BYTES_VERIFIED, State.SUSPECT):
        return
    already_reported = row.state == State.SUSPECT
    has_source = is_usable(BackupArchive.objects.filter(pk=row.archive_id_snapshot).first())
    row.state = State.PENDING if has_source else State.SUSPECT
    row.verified_at = None
    row.verified_size_bytes = None
    row.verified_sha256 = ""
    row.attempts = 0
    row.next_attempt_at = timezone.now() + (timedelta() if has_source else RETRY_AFTER)
    row.last_error_code = f"reverify_{code}"[:64]
    row.save()
    if already_reported:
        return
    logger.critical(
        "backup_offsite_copy_corrupted",
        extra={"destination_id": row.destination_id, "archive_id": str(row.archive_id_snapshot)},
    )
    audit.record(
        None,
        "backup.offsite_copy_corrupted",
        target=row,
        meta={"destination_id": row.destination_id, "archive_id": str(row.archive_id_snapshot)},
    )
