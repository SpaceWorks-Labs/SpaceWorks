"""Persist supervisor facts outside a database that is about to be replaced."""

import json
from datetime import datetime, timedelta
from pathlib import Path

import logging

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import transaction
from django.utils import timezone

from apps.backup import storage
from apps.backup.models import (
    BackupArchive,
    DeploymentRecoveryState,
    PlatformBackupSettings,
    RestoreOperation,
)

logger = logging.getLogger(__name__)


def _control_fields(control):
    """The decision and deadline a control record carries, validated before any write."""
    decision = control.get("decision") if isinstance(control, dict) else None
    if decision not in RestoreOperation.Decision.values:
        raise CommandError(f"The control record has no valid restore decision (got {decision!r}).")
    raw = control.get("decision_deadline_at")
    if raw in (None, ""):
        return decision, None
    try:
        deadline = datetime.fromisoformat(raw)
    except (TypeError, ValueError):
        raise CommandError("The control record decision_deadline_at is not an ISO-8601 timestamp.") from None
    if timezone.is_naive(deadline):
        raise CommandError("The control record decision_deadline_at must carry a UTC offset.")
    return decision, deadline


def export_control_record(restore_id, output, decision=None):
    restore = RestoreOperation.objects.get(pk=restore_id)
    payload = {
        "decision": decision or restore.decision,
        "restore_diff": restore.restore_diff,
        "decision_deadline_at": (
            restore.decision_deadline_at.isoformat()
            if restore.decision_deadline_at else None
        ),
        "fencing_token": str(restore.fencing_token or ""),
        "requested_by_username": restore.requested_by_username_snapshot,
    }
    path = Path(output)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, sort_keys=True), encoding="utf-8")
    return path


@transaction.atomic
def rehydrate_control_record(restore_id, options):
    from apps.accounts.models import User
    from apps.backup.services_access import (
        invalidate_download_tokens_after_restore as invalidate_archive_download_tokens_after_restore,
    )
    from apps.data_export.restore_hooks import invalidate_download_tokens_after_restore
    from apps.tenant_migration.restore_hooks import (
        invalidate_download_tokens_after_restore as invalidate_tenant_dump_download_tokens_after_restore,
    )

    control = json.loads(Path(options["control_record"]).read_text(encoding="utf-8"))
    decision, deadline = _control_fields(control)
    manifest = json.loads(Path(options["manifest"]).read_text(encoding="utf-8"))
    completed_at = timezone.now()
    archive =BackupArchive.objects.select_for_update().get(
        pk=options["archive_id"]
    )
    archive.status = BackupArchive.Status.AVAILABLE
    archive.manifest = manifest
    archive.age_encrypted = True
    archive.completed_at = completed_at
    archive.failure_detail = ""
    if archive.expires_at is None:
        archive.expires_at = completed_at + timedelta(
            days=PlatformBackupSettings.load().retention_days
        )
    archive.save(
        update_fields=(
            "status",
            "manifest",
            "age_encrypted",
            "completed_at",
            "failure_detail",
            "expires_at",
            "updated_at",
        )
    )
    transaction.on_commit(
        lambda: storage.delete_archive_prefix(
            f"backup-archives/staging/{archive.pk}/"
        )
    )
    requested_by = User.objects.filter(
        username=control.get("requested_by_username", "")
    ).first()
    restore, _ = RestoreOperation.objects.update_or_create(
        pk=restore_id,
        defaults={
            "archive_id": options["archive_id"],
            "kind": options["kind"],
            "requested_by": requested_by,
            "requested_by_username_snapshot": control.get("requested_by_username", ""),
            "stage": RestoreOperation.Stage.DB_RESTORING,
            "decision": decision,
            "restore_diff": control.get("restore_diff") or {},
            "decision_deadline_at": deadline,
            "fencing_token": control.get("fencing_token") or None,
        },
    )
    # Lock order: archive, restore row, then the recovery singleton. Every restore_services / recovery path locks the
    # restore row BEFORE the state row, so taking the state first here could deadlock against them.
    DeploymentRecoveryState.objects.get_or_create(pk=1)
    state = DeploymentRecoveryState.objects.select_for_update().get(pk=1)
    state.mode = DeploymentRecoveryState.Mode.QUIESCED
    state.active_restore = restore
    state.save(update_fields=("mode", "active_restore", "updated_at"))
    from apps.makerspaces.models import Makerspace
    from apps.makerspaces.loan_context_generations import rotate
    from apps.data_export.loan_context_integrity import validate_loan_context_import
    for space in Makerspace.objects.select_for_update().order_by('pk').iterator():
        validate_loan_context_import(space.pk)
        rotate(space)
    count = invalidate_download_tokens_after_restore()
    archive_count = invalidate_archive_download_tokens_after_restore()
    tenant_dump_count = invalidate_tenant_dump_download_tokens_after_restore()
    logger.info(
        "restore_download_bearers_cleared",
        extra={
            "restore_id": str(restore_id),
            "data_export_bearers_cleared": count,
            "archive_bearers_cleared": archive_count,
            "tenant_dump_bearers_cleared": tenant_dump_count,
        },
    )
    return restore


def validate_restored_state(restore_id):
    restore = RestoreOperation.objects.get(pk=restore_id)
    if restore.stage != RestoreOperation.Stage.VALIDATING:
        raise RuntimeError("Only the validating stage can run restored-state checks.")
    call_command("check", verbosity=0)
    from apps.accounts.token_guard import validate_token_configuration
    from apps.backup.route_guard import validate_recovery_route_allowlists
    from apps.encryption.readiness import assert_ready

    assert_ready()
    validate_token_configuration()
    validate_recovery_route_allowlists()
    from .public_page_verification import verify_public_pages
    verify_public_pages()
