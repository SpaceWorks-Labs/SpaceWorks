"""Persist supervisor facts outside a database that is about to be replaced."""

import json
from datetime import datetime
import hmac
import os
from pathlib import Path
import re

import logging

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import transaction
from django.utils import timezone

from apps.core.lock_order import lock_makerspace_rows
from apps.audit import services as audit
from apps.backup import storage
from apps.backup.outer_manifest import manifest_digest
from apps.backup.restore_diff import sanitize_restore_diff
from apps.backup.models import (
    BackupArchive,
    DeploymentRecoveryState,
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
    restore = RestoreOperation.objects.select_related("archive").get(pk=restore_id)
    archive = restore.archive
    recorded_decision = (
        RestoreOperation.Decision.RESET if restore.kind == RestoreOperation.Kind.DISASTER else restore.decision
    )
    if recorded_decision not in {RestoreOperation.Decision.PROCEED, RestoreOperation.Decision.RESET}:
        raise CommandError("The restore has no recorded decision to proceed.")
    if decision is not None and decision != recorded_decision:
        raise CommandError("The host decision differs from the recorded restore decision.")
    archive_facts = {
        "id": str(archive.pk),
        "object_key": archive.object_key,
        "sha256": archive.archive_sha256,
        "size_bytes": archive.size_bytes,
        "completed_at": archive.completed_at.isoformat() if archive.completed_at else None,
        "expires_at": archive.expires_at.isoformat() if archive.expires_at else None,
        "manifest_sha256": manifest_digest(archive.manifest),
    }
    _archive_fields(archive_facts, archive.manifest, str(archive.pk))
    payload = {
        "restore_id": str(restore.pk),
        "kind": restore.kind,
        "requested_by_id": restore.requested_by_id,
        "archive": archive_facts,
        "decision": recorded_decision,
        "restore_diff": sanitize_restore_diff(restore.restore_diff),
        "decision_deadline_at": (
            restore.decision_deadline_at.isoformat()
            if restore.decision_deadline_at else None
        ),
        "fencing_token": str(restore.fencing_token or ""),
        "requested_by_username": restore.requested_by_username_snapshot,
    }
    path = Path(output)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        os.fchmod(handle.fileno(), 0o600)
        json.dump(payload, handle, sort_keys=True)
        handle.flush()
        os.fsync(handle.fileno())
    return path


def _archive_fields(facts, manifest, archive_id):
    try:
        if (
            facts["id"] != archive_id or manifest["archive_id"] != archive_id
            or not hmac.compare_digest(facts["manifest_sha256"], manifest_digest(manifest))
            or not re.fullmatch(r"[0-9a-f]{64}", facts["sha256"])
            or type(facts["size_bytes"]) is not int or facts["size_bytes"] <= 0
            or not re.fullmatch(
                rf"backup-archives/deployment/{re.escape(archive_id)}(?:\.[0-9a-f]{{32}})?\.tar\.age",
                facts["object_key"],
            )
        ):
            raise ValueError
        completed = datetime.fromisoformat(facts["completed_at"])
        expires = datetime.fromisoformat(facts["expires_at"])
        if timezone.is_naive(completed) or timezone.is_naive(expires) or expires <= completed:
            raise ValueError
    except (KeyError, TypeError, ValueError) as exc:
        raise CommandError("The selected archive does not match the restore control record.") from exc
    return {
        "object_key": facts["object_key"], "archive_sha256": facts["sha256"],
        "size_bytes": facts["size_bytes"], "completed_at": completed, "expires_at": expires,
    }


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
    if (
        control.get("restore_id") != str(restore_id) or control.get("kind") != options["kind"]
        or ("requested_by" in options and control.get("requested_by_id") != options["requested_by"])
        or decision not in {RestoreOperation.Decision.PROCEED, RestoreOperation.Decision.RESET}
        or (options["kind"] == RestoreOperation.Kind.DISASTER and decision != RestoreOperation.Decision.RESET)
    ):
        raise CommandError("The selected restore does not match its control record.")
    archive_id = str(options["archive_id"])
    fields = _archive_fields(control.get("archive"), manifest, archive_id)
    from apps.makerspaces.models import Makerspace
    spaces = list(lock_makerspace_rows(Makerspace.objects.values_list("pk", flat=True), role="lock_only"))
    archive = BackupArchive.objects.select_for_update().filter(pk=archive_id).first()
    if archive is None:
        archive = BackupArchive(id=archive_id, scope=BackupArchive.Scope.DEPLOYMENT)
    elif archive.scope != BackupArchive.Scope.DEPLOYMENT or archive.expires_at not in (None, fields["expires_at"]):
        raise CommandError("The selected archive conflicts with the restored archive row.")
    for field, value in fields.items():
        setattr(archive, field, value)
    archive.status = BackupArchive.Status.AVAILABLE
    archive.manifest = manifest
    archive.age_encrypted = True
    archive.failure_detail = ""
    archive.save()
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
            "restore_diff": sanitize_restore_diff(control.get("restore_diff") or {}),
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
    from apps.makerspaces.loan_context_generations import rotate
    from apps.data_export.loan_context_integrity import validate_loan_context_import
    for space in spaces:
        validate_loan_context_import(space.pk)
        rotate(space)
    count = invalidate_download_tokens_after_restore()
    archive_count = invalidate_archive_download_tokens_after_restore()
    tenant_dump_count = invalidate_tenant_dump_download_tokens_after_restore()
    audit.record(requested_by, "backup.restore_stage_changed", target=restore,
                 meta={"before": RestoreOperation.Stage.QUIESCED, "after": restore.stage})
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
