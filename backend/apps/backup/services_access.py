"""Download-token and retained-byte lifecycle for completed archives."""
from django.utils.translation import gettext
from apps.core.lock_order import lock_audited_rows, lock_makerspaces
from apps.operations.cloud_jobs import bounded, rotation


import hashlib
import hmac
import secrets
from contextlib import nullcontext
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.audit import services as audit
from apps.backup import storage
from apps.backup.archive_integrity import replacement_is_intact
from apps.backup.artifact_ledger import mark_managed_bytes_deleted
from apps.backup.models import (
    BackupArchive, BackupArtifactLedger, MakerspaceRestoreOperation, RestoreOperation,
)
from apps.backup.restore_services import TERMINAL_RESTORE_STAGES
from apps.backup.retention import is_usable, superseded_archives
from apps.operations.sweep_isolation import keep_going
from apps.space_controls.write_policy import BOTH, permitted
from apps.tenant_migration.gate_locks import try_acquire_shared
from apps.tenant_migration.gate_runtime import http_boundary_tenant_write
from apps.tenant_migration.models_source_gate import SourceMigrationGate as Gate


class DownloadTokenError(RuntimeError):
    pass


@transaction.atomic
def issue_download_token(archive, actor):
    lock_makerspaces((archive.makerspace_id,), role="lock_only")
    locked = BackupArchive.objects.select_for_update().get(pk=archive.pk)
    if not is_usable(locked):
        raise ValidationError(gettext("This backup archive is not available for download."))
    raw = secrets.token_urlsafe(32)
    locked.download_token_digest = hashlib.sha256(raw.encode()).hexdigest()
    locked.download_token_expires_at = timezone.now() + timedelta(
        seconds=settings.BACKUP_DOWNLOAD_TTL_SECONDS
    )
    locked.download_token_consumed_at = None
    locked.save(update_fields=(
        "download_token_digest", "download_token_expires_at",
        "download_token_consumed_at", "updated_at",
    ))
    audit.record(
        actor, "backup.download_url_issued", makerspace=locked.makerspace,
        target=locked, meta={"archives_outside_purge_guarantee": True},
    )
    return raw, locked.download_token_expires_at


def open_download(archive_id, raw, admit=None):
    """``admit`` may refuse before the link is used up. A backup link records no person, so it counts by archive."""
    return _claim_download(archive_id, raw, storage.open_archive, admit)


def consume_download_token(archive_id, raw):
    return _claim_download(archive_id, raw, None)[0]


def _claim_download(archive_id, raw, opener, admit=None):
    expected = hashlib.sha256(raw.encode()).hexdigest()
    query = BackupArchive.objects.filter(pk=archive_id)
    archive = query.first()
    _validate_token(archive, expected, timezone.now())
    if admit:
        admit(f"backup:{archive.pk}")
    gate = http_boundary_tenant_write(archive.makerspace_id) if archive.makerspace_id else nullcontext()
    # A paused or read-only space is still backed up, so its backup can be fetched; a copy or move still refuses.
    with permitted(BOTH), gate, transaction.atomic():
        lock_makerspaces((archive.makerspace_id,), role="lock_only")
        archive = query.select_for_update().first()
        now = timezone.now()
        _validate_token(archive, expected, now)
        try:
            body = opener(archive.object_key) if opener else None
        except storage.BackupStorageError as exc:
            failure = exc
            audit.record(None, "backup.download_open_failed", makerspace=archive.makerspace, target=archive)
        else:
            archive.download_token_consumed_at = now
            archive.save(update_fields=("download_token_consumed_at", "updated_at"))
            audit.record(None, "backup.downloaded", makerspace=archive.makerspace, target=archive)
            return archive, body
    raise failure


def _validate_token(archive, expected, now):
    if not (
        is_usable(archive, now)
        and archive.download_token_digest and archive.download_token_consumed_at is None
        and archive.download_token_expires_at and archive.download_token_expires_at > now
        and hmac.compare_digest(archive.download_token_digest, expected)
    ):
        raise DownloadTokenError("The backup download is invalid, expired, or already used.")


def invalidate_download_tokens_after_restore(*, using="default"):
    """Restore hook: copied archive bearers must never be usable; the download is anonymous."""
    return BackupArchive.objects.using(using).exclude(download_token_digest="").update(
        download_token_digest="",
        download_token_expires_at=None,
        download_token_consumed_at=None,
    )


def purge_expired_archives(limit=100):
    """Delete managed bytes of archives past retention.

    Rows already marked EXPIRED (kept because a restore references them) are excluded:
    re-selecting them every run let 100 of them starve every newer expired archive of
    pruning forever. Non-terminal rows are never pruned underneath a running build.
    """
    # In turn: one whose bytes cannot be deleted, or whose newer backup cannot be read, stays expired.
    archives = rotation.turn(_prunable_archives(), "expired-archives", limit)
    checked = {}
    deleted = 0
    for archive in bounded.page(archives, "expired-archives"):
        with keep_going("expired_backup_purge", archive_id=str(archive.pk)):
            if _may_go(archive, checked):
                deleted += _purge_archive(archive.pk)
    return deleted


def _may_go(archive, checked):
    """Outside every lock: read the newer backup back before the older one is deleted."""
    if archive.status != BackupArchive.Status.AVAILABLE or (
        archive.scope == BackupArchive.Scope.MAKERSPACE and archive.makerspace_id is None
    ):
        return True
    return replacement_is_intact(archive, checked)


def archives_without_active_restores():
    pending_restore = RestoreOperation.objects.filter(archive_id=OuterRef("pk")).exclude(
        stage__in=TERMINAL_RESTORE_STAGES,
    )
    pending_space_restore = MakerspaceRestoreOperation.objects.filter(archive_id=OuterRef("pk")).exclude(
        stage__in=MakerspaceRestoreOperation.TERMINAL,
    )
    # Its file restore can still be repeated from this archive, until a newer restore starts.
    newer_restore = MakerspaceRestoreOperation.objects.filter(
        makerspace_id=OuterRef("makerspace_id"), applied_at__gt=OuterRef("applied_at"))
    files_missing = MakerspaceRestoreOperation.objects.filter(
        ~Exists(newer_restore), archive_id=OuterRef("pk"), stage=MakerspaceRestoreOperation.Stage.FAILED,
        error_code="objects_incomplete")
    return BackupArchive.objects.filter(
        ~Exists(pending_restore), ~Exists(pending_space_restore), ~Exists(files_missing),
    )


def running_moves():
    """Gates of a move or exit copy that still runs: an audit entry would change what it has frozen."""
    return Gate.objects.filter(
        state__in=(Gate.State.DRAINING, Gate.State.QUIESCED), lease_expires_at__gt=timezone.now(),
    ).exclude(purpose=Gate.Purpose.BACKUP)


def _prunable_archives():
    """Expired archives, except the newest good one of the platform and of each space.

    Retention is a promise: a paused, archived, closed or moved-out space is cleaned up too (decision 2477).
    Only a move or exit copy that still runs makes its space wait, since the audit entry would change what was
    frozen. A backup's own pause does not: it copies the database from one snapshot.
    """
    expired = archives_without_active_restores().filter(expires_at__lte=timezone.now()).exclude(
        makerspace_id__in=running_moves().values("makerspace_id"))
    return expired.filter(
        Q(status=BackupArchive.Status.FAILED) | Q(pk__in=superseded_archives(expired).values("pk")))


@transaction.atomic
def _purge_archive(archive_id):
    space_id = _prunable_archives().filter(pk=archive_id).values_list("makerspace_id", flat=True).first()
    # With this lock no move starts before the purge ends; one that started since the choice is seen below.
    if space_id is not None and not try_acquire_shared(space_id):
        return False
    archive = lock_audited_rows(_prunable_archives().filter(pk=archive_id), role="lock_only", skip_locked=True).first()
    if archive is None or not _prunable_archives().filter(pk=archive_id).exists():
        return False
    if not storage.delete_archive(archive.object_key):
        return False
    # Keep the locator retryable until both staging layouts are gone.
    if not storage.delete_archive_prefix(f"backup-archives/staging/{archive.pk}/"):
        return False
    if not storage.delete_archive(storage.staging_locator(archive.pk)):
        return False
    if archive.staging_object_key and not storage.delete_archive(archive.staging_object_key):
        return False
    ledger = BackupArtifactLedger.objects.filter(pk=archive.pk).first()
    if ledger and ledger.staging_locator and not storage.delete_archive(ledger.staging_locator):
        return False
    if ledger and ledger.state in {
        BackupArtifactLedger.State.AVAILABLE,
        BackupArtifactLedger.State.SUPERSEDED,
    }:
        mark_managed_bytes_deleted(ledger.artifact_id)
    kept = archive.restores.exists() or archive.space_restores.exists()
    audit.record(
        None, "backup.archive_pruned", makerspace=archive.makerspace, target=archive,
        meta={
            "scope": archive.scope, "row_kept_for_restore_history": kept,
            "size_bytes_before": archive.size_bytes, "size_bytes_after": 0,
            "archives_outside_purge_guarantee": True,
        },
    )
    if kept:
        archive.status = BackupArchive.Status.EXPIRED
        archive.size_bytes = 0
        archive.download_token_digest = ""
        archive.download_token_expires_at = None
        archive.save(update_fields=(
            "status", "size_bytes", "download_token_digest",
            "download_token_expires_at", "updated_at",
        ))
    else:
        archive.delete()
    return True
