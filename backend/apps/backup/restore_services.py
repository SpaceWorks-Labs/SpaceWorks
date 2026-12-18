from django.utils.translation import gettext
import uuid
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError

from apps.audit import services as audit
from apps.backup.digests import SUPPORTED_ARCHIVE_FORMATS
from apps.backup.models import BackupArchive, DeploymentRecoveryState, RestoreOperation


TERMINAL_RESTORE_STAGES = (
    RestoreOperation.Stage.COMPLETED, RestoreOperation.Stage.RESTORED_QUARANTINED,
    RestoreOperation.Stage.FAILED, RestoreOperation.Stage.ABORTED,
)


ALLOWED_STAGE_TRANSITIONS = {
    RestoreOperation.Stage.REQUESTED: {RestoreOperation.Stage.CLAIMED},
    RestoreOperation.Stage.CLAIMED: {RestoreOperation.Stage.PREFLIGHT},
    RestoreOperation.Stage.PREFLIGHT: {RestoreOperation.Stage.QUIESCED},
    RestoreOperation.Stage.QUIESCED: {
        RestoreOperation.Stage.DB_RESTORING,
        RestoreOperation.Stage.ABORTED,
    },
    RestoreOperation.Stage.DB_RESTORING: {
        RestoreOperation.Stage.OBJECTS_RESTORING,
        RestoreOperation.Stage.ROLLING_BACK,
    },
    RestoreOperation.Stage.OBJECTS_RESTORING: {
        RestoreOperation.Stage.VALIDATING,
        RestoreOperation.Stage.ROLLING_BACK,
    },
    RestoreOperation.Stage.VALIDATING: {
        RestoreOperation.Stage.COMPLETED,
        RestoreOperation.Stage.RESTORED_QUARANTINED,
        RestoreOperation.Stage.ROLLING_BACK,
    },
    RestoreOperation.Stage.ROLLING_BACK: {RestoreOperation.Stage.FAILED},
}


@transaction.atomic
def request_restore(actor, archive, kind):
    from .cloud_operations import require_host
    require_host("deployment_restore_requires_host_supervisor")
    archive = BackupArchive.objects.select_for_update().filter(pk=getattr(archive, "pk", None)).first()
    if archive is None:
        raise ValidationError(gettext("The selected archive is not available."))
    if archive.scope != BackupArchive.Scope.DEPLOYMENT:
        raise ValidationError(gettext("Only full-deployment archives can be restored by Phase 5A."))
    manifest = archive.manifest
    if (
        not isinstance(manifest, dict)
        or manifest.get("format") not in SUPPORTED_ARCHIVE_FORMATS
    ):
        raise ValidationError(
            gettext("Restore refused [format_unsupported]: "
            "the deployment archive format is unsupported.")
        )
    if (
        archive.status != BackupArchive.Status.AVAILABLE
        or archive.expires_at is None
        or archive.expires_at <= timezone.now()
    ):
        raise ValidationError(gettext("The selected archive is not available."))
    state = _locked_state()
    if state.mode != DeploymentRecoveryState.Mode.NORMAL:
        raise ValidationError(gettext("A restore cannot be requested while recovery is already active."))
    if RestoreOperation.objects.exclude(stage__in=TERMINAL_RESTORE_STAGES).exists():
        raise ValidationError(gettext("Another restore is already active."))
    restore = RestoreOperation.objects.create(
        archive=archive,
        kind=kind,
        requested_by=actor,
        requested_by_username_snapshot=actor.username,
    )
    audit.record(actor, "backup.restore_requested", target=restore, meta={"kind": kind})
    return restore


@transaction.atomic
def claim_restore(restore_id):
    restore = RestoreOperation.objects.select_for_update().get(pk=restore_id)
    if restore.stage != RestoreOperation.Stage.REQUESTED:
        return None
    restore.stage = RestoreOperation.Stage.CLAIMED
    restore.fencing_token = uuid.uuid4()
    restore.supervisor_heartbeat_at = timezone.now()
    restore.save()
    _audit_stage(restore, RestoreOperation.Stage.REQUESTED)
    return restore


@transaction.atomic
def prepare_restore_resume(restore_id, error=""):
    """Rewind only stages whose table declares that no destructive effect exists."""
    restore = RestoreOperation.objects.select_for_update().get(pk=restore_id)
    if restore.stage not in {
        RestoreOperation.Stage.CLAIMED,
        RestoreOperation.Stage.PREFLIGHT,
        RestoreOperation.Stage.QUIESCED,
    }:
        return False
    before = restore.stage
    if before == RestoreOperation.Stage.QUIESCED and restore.decision == RestoreOperation.Decision.PENDING:
        restore.stage = RestoreOperation.Stage.PREFLIGHT
        restore.decision = RestoreOperation.Decision.PENDING
        restore.restore_diff = {}
        restore.decision_deadline_at = None
        state = _locked_state()
        state.mode = DeploymentRecoveryState.Mode.NORMAL
        state.active_restore = None
        state.save(update_fields=("mode", "active_restore", "updated_at"))
    restore.error_detail = str(error)[:500]
    restore.supervisor_heartbeat_at = timezone.now()
    restore.save()
    if restore.stage != before:
        _audit_stage(restore, before)
    if error:
        audit.record(restore.requested_by, "backup.restore_paused", target=restore,
                     meta={"before": before, "after": restore.stage})
    return True


@transaction.atomic
def set_stage(restore_id, stage, *, error=""):
    restore = RestoreOperation.objects.select_for_update().get(pk=restore_id)
    before = restore.stage
    allowed = ALLOWED_STAGE_TRANSITIONS.get(before, set())
    if stage == RestoreOperation.Stage.FAILED and restore.stage not in {
        RestoreOperation.Stage.COMPLETED,
        RestoreOperation.Stage.RESTORED_QUARANTINED,
        RestoreOperation.Stage.ABORTED,
    }:
        allowed = {*allowed, RestoreOperation.Stage.FAILED}
    if stage not in allowed:
        raise ValidationError(
            gettext('Restore stage cannot move from {stage} to {stage2}.').format(stage=restore.stage, stage2=stage)
        )
    returning_to_normal = (
        stage == RestoreOperation.Stage.COMPLETED
        and restore.kind == RestoreOperation.Kind.ROLLBACK_IN_PLACE
    )
    restore.stage = stage
    restore.supervisor_heartbeat_at = timezone.now()
    restore.error_detail = str(error)[:500]
    if stage in {RestoreOperation.Stage.COMPLETED, RestoreOperation.Stage.FAILED, RestoreOperation.Stage.ABORTED}:
        restore.completed_at = timezone.now()
    restore.save()
    _audit_stage(restore, before)
    if returning_to_normal:
        state = _locked_state()
        state.mode = DeploymentRecoveryState.Mode.NORMAL
        state.active_restore = None
        state.save(update_fields=("mode", "active_restore", "updated_at"))
        audit.record(
            restore.requested_by,
            "backup.restore_completed",
            target=restore,
        )
    return restore


@transaction.atomic
def enter_quiescence(restore_id):
    restore = RestoreOperation.objects.select_for_update().get(pk=restore_id)
    state = _locked_state()
    if (
        restore.stage == RestoreOperation.Stage.QUIESCED
        and state.mode == DeploymentRecoveryState.Mode.QUIESCED
        and state.active_restore_id == restore.pk
    ):
        return restore
    if restore.stage != RestoreOperation.Stage.PREFLIGHT:
        raise ValidationError(gettext("Only a preflighted restore can enter quiescence."))
    restore.stage = RestoreOperation.Stage.QUIESCED
    restore.decision = RestoreOperation.Decision.PENDING
    restore.save()
    state.mode = DeploymentRecoveryState.Mode.QUIESCED
    state.active_restore = restore
    state.save(update_fields=("mode", "active_restore", "updated_at"))
    _audit_stage(restore, RestoreOperation.Stage.PREFLIGHT)
    return restore


@transaction.atomic
def record_restore_diff(restore_id, report):
    restore = RestoreOperation.objects.select_for_update().get(pk=restore_id)
    state = _locked_state()
    if not _is_quiesced(restore, state):
        raise ValidationError(gettext("Restore diff can only be recorded while writers are quiesced."))
    if restore.decision != RestoreOperation.Decision.PENDING:
        return restore
    from .restore_diff import sanitize_restore_diff
    restore.restore_diff = sanitize_restore_diff(report)
    restore.decision_deadline_at = timezone.now() + timedelta(
        seconds=settings.BACKUP_DECISION_SECONDS
    )
    restore.save(update_fields=("restore_diff", "decision_deadline_at", "updated_at"))
    return restore


@transaction.atomic
def decide_restore(actor, restore_id, decision):
    restore = RestoreOperation.objects.select_for_update().filter(pk=restore_id).first()
    if restore is None:  # decision 1129(b): an unknown id is a typed 404, not a DoesNotExist 500
        raise NotFound(gettext("Restore operation not found."))
    if decision not in {RestoreOperation.Decision.PROCEED, RestoreOperation.Decision.RESET, RestoreOperation.Decision.ABORT}:
        raise ValidationError({"decision": gettext("Choose proceed, reset, or abort.")})
    if restore.decision != RestoreOperation.Decision.PENDING:
        if restore.decision == decision:
            return restore
        raise ValidationError({
            "detail": gettext("A decision has already been recorded for this restore."),
            "code": "restore_decision_recorded",
        })
    state = _locked_state()
    now = timezone.now()
    if not _is_quiesced(restore, state):
        raise ValidationError(gettext("This restore is not awaiting a decision under quiescence."))
    if not restore.decision_deadline_at or restore.decision_deadline_at <= now:
        _abort_locked(restore, state, "The bounded decision window expired.")
        audit.record(
            actor,
            "backup.restore_decision_expired",
            target=restore,
            meta={"destructive_effect": False},
        )
        return restore
    restore.decision = decision
    if decision == RestoreOperation.Decision.ABORT:
        _abort_locked(restore, state, "Aborted by the operator.")
    else:
        restore.save(update_fields=("decision", "updated_at"))
    audit.record(actor, "backup.restore_decided", target=restore, meta={
        "decision": decision, "before": RestoreOperation.Decision.PENDING, "after": decision,
    })
    return restore


def _abort_locked(restore, state, reason):
    restore.decision = RestoreOperation.Decision.ABORT
    restore.stage = RestoreOperation.Stage.ABORTED
    restore.error_detail = reason
    restore.completed_at = timezone.now()
    restore.save()
    state.mode = DeploymentRecoveryState.Mode.NORMAL
    state.active_restore = None
    state.save(update_fields=("mode", "active_restore", "updated_at"))


def expire_restore_decision(restore_id, *, using):
    with transaction.atomic(using=using):
        restore = RestoreOperation.objects.using(using).select_for_update().get(pk=restore_id)
        if restore.decision != RestoreOperation.Decision.PENDING:
            return restore.decision
        state = DeploymentRecoveryState.objects.using(using).select_for_update().get(pk=1)
        if not _is_quiesced(restore, state):
            raise ValidationError(gettext("This restore is not awaiting a decision under quiescence."))
        _abort_locked(restore, state, "The bounded decision window expired.")
        audit.record(None, "backup.restore_decision_expired", target=restore, using=using,
                     meta={"destructive_effect": False})
        return restore.decision


def _is_quiesced(restore, state):
    return (
        restore.stage == RestoreOperation.Stage.QUIESCED
        and state.mode == DeploymentRecoveryState.Mode.QUIESCED
        and state.active_restore_id == restore.pk
    )


def _audit_stage(restore, before):
    audit.record(restore.requested_by, "backup.restore_stage_changed", target=restore,
                 meta={"before": before, "after": restore.stage})


def _locked_state():
    DeploymentRecoveryState.objects.get_or_create(pk=1)
    return DeploymentRecoveryState.objects.select_for_update().get(pk=1)
