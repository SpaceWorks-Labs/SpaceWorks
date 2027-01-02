"""Who may build and promote an archive: each claim is one locked, conditional update."""

import logging

from django.db import transaction
from django.utils import timezone

from apps.backup.models import BackupArchive
from apps.core.lock_order import lock_audited_rows


logger = logging.getLogger("apps.backup.services_archives")


@transaction.atomic
def _claim_archive(archive_id, holder):
    staging_key = f"backup-archives/staging/{archive_id}/{holder}.tar.age"
    claimed = lock_audited_rows(BackupArchive.objects.filter(
        pk=archive_id,
        status=BackupArchive.Status.PENDING,
        build_holder__isnull=True,
    ), role="lock_only").update(
        status=BackupArchive.Status.RUNNING,
        build_holder=holder,
        staging_object_key=staging_key,
        started_at=timezone.now(),
        failure_detail="",
        updated_at=timezone.now(),
    )
    if not claimed:
        logger.info("backup_archive_claim_lost", extra={"archive_id": str(archive_id)})
        return None
    return BackupArchive.objects.get(pk=archive_id)


@transaction.atomic
def _claim_promotion(archive_id, holder):
    claimed = lock_audited_rows(BackupArchive.objects.filter(
        pk=archive_id,
        status=BackupArchive.Status.RUNNING,
        build_holder=holder,
    ), role="lock_only").update(status=BackupArchive.Status.PROMOTING, updated_at=timezone.now())
    if not claimed:
        logger.warning(
            "backup_archive_promotion_claim_lost",
            extra={"archive_id": str(archive_id)},
        )
    return bool(claimed)
