"""The self-host move (release 2 L11, BK-90; #111 Q2/Q7, #128 C-18/C-23, #137 Q-B1, #160).

1. A Space Manager REQUESTS a move with a note and reads its status. Nothing else: no
   download, no recipient, no export of their own (#111 Q2).
2. The superadmin approves (or rejects) it in /control/, then RUNS the export there with
   a one-shot age recipient the target operator supplied. The archive is the PORTABLE
   tenant-migration archive (format 2) -- the path that carries U-D's credential block,
   so staff AND members keep their sign-in on the target (#160) -- encrypted to that
   one-shot key plus the platform key (#111 Q7). Running it approves the space's full
   identity closure in the same superadmin act (everyone moves with their space).
3. The target operator imports it on a fresh self-host install with
   ``manage.py import_portable_tenant_dump`` through the ordinary admission and
   identity-decision flow.

Every step is audited (``selfhost_move.*``); the space's Space Managers are told of each
status change and the superadmins of a new request.
"""
import hashlib
from datetime import timedelta
from pathlib import Path
import uuid

from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.translation import gettext
from rest_framework.exceptions import ValidationError

from apps.core.lock_order import lock_audited_rows, lock_makerspace, lock_makerspace_rows, lock_makerspaces, lock_related_makerspaces
from apps.audit import services as audit

from .gate_runtime import assert_write_allowed
from .models_selfhost_move import SelfHostMoveRequest
from .move_window import require_move_window, require_window_still_open
from .preflight import check_server_can_move
from .selfhost_move_refusals import MoveConflict, require_source
from .source_gate_sweep import hold_freeze_of, release_run_of

Status = SelfHostMoveRequest.Status


def latest_request(makerspace):
    return SelfHostMoveRequest.objects.filter(makerspace=makerspace).first()


def request_move(actor, makerspace, note=""):
    require_source(check_server_can_move, makerspace)
    try:
        with transaction.atomic():
            makerspace = lock_makerspace(makerspace.pk, role="write", no_key=True)
            move = SelfHostMoveRequest.objects.create(makerspace=makerspace, requested_by=actor,
                                                      note=str(note or "").strip()[:2000])
            audit.record(actor, "selfhost_move.requested", makerspace=makerspace, target=move,
                         meta={"status": move.status})
    except IntegrityError:
        raise MoveConflict("move_request_exists", gettext("This space already has an open move request.")) from None
    from .selfhost_move_notifications import notify_requested, notify_status
    notify_requested(move)
    notify_status(move)
    return move


def _locked(move, *expected):
    locked = lock_related_makerspaces(
        SelfHostMoveRequest.objects.select_related('makerspace')
        .filter(pk=move.pk), role="lock_only",
    ).select_for_update(of=('self',)).get()
    if locked.status not in expected:
        code = "move_not_approved" if Status.APPROVED in expected else "move_request_closed"
        raise MoveConflict(code, gettext("This move request is %(status)s.") % {"status": locked.get_status_display().lower()})
    return locked


def decide(actor, move, *, approve, note=""):
    _require_superadmin(actor)
    if approve:
        require_source(check_server_can_move, move.makerspace)
    with transaction.atomic():
        locked = _locked(move, Status.REQUESTED)
        locked.status = Status.APPROVED if approve else Status.REJECTED
        locked.decided_by, locked.decided_at = actor, timezone.now()
        locked.decision_note = str(note or "").strip()[:500]
        locked.save(update_fields=["status", "decided_by", "decided_at", "decision_note", "updated_at"])
        if approve:
            audit.record(actor, "selfhost_move.approved", makerspace=locked.makerspace, target=locked,
                         meta={"status": locked.status})
        else:
            audit.record(actor, "selfhost_move.rejected", makerspace=locked.makerspace, target=locked,
                         meta={"status": locked.status})
    from .selfhost_move_notifications import notify_status
    notify_status(locked)
    return locked


def platform_move_recipient():
    """The platform key a move export encrypts to; a key rotated out is never used again (decision 2056)."""
    from apps.backup.age_recipients import canonical_recipient, platform_recipient
    from apps.backup.build_errors import BackupBuildError
    from apps.backup.platform_key_rotation import assert_not_retired
    try:
        selected = platform_recipient()
    except BackupBuildError:
        raise MoveConflict("platform_key_missing", gettext("BACKUP_AGE_RECIPIENT must be configured before a move export.")) from None
    try:
        assert_not_retired([selected])
    except BackupBuildError:
        raise MoveConflict("platform_key_retired", gettext(
            "BACKUP_AGE_RECIPIENT names a key that was rotated out; configure the new platform key before a move export."
        )) from None
    try:
        return canonical_recipient(selected["public_recipient"])
    except DjangoValidationError:
        return str(selected["public_recipient"]).strip().lower()


def canonical_one_shot_recipient(raw):
    from apps.backup.age_recipients import canonical_recipient, fingerprint_for
    try:
        value = canonical_recipient(raw)
    except DjangoValidationError:
        raise ValidationError({"recipient": gettext("Paste the target server's age public key (age1...).")},
                              code="recipient_key_invalid") from None
    if value == platform_move_recipient():
        raise ValidationError({"recipient": gettext("Use the target server's own key, not the platform key.")},
                              code="recipient_key_invalid")
    return value, fingerprint_for(value)


def start_export(actor, move, recipient):
    """Claim the export (approved -> exporting) and hand it to the worker."""
    _require_superadmin(actor)
    require_move_window(actor, move)
    value, fingerprint = canonical_one_shot_recipient(recipient)
    require_source(check_server_can_move, move.makerspace)  # the row scan is the job's
    try:
        with transaction.atomic():
            # A failed export may be run again with a (possibly new) target key.
            earlier = SelfHostMoveRequest.objects.filter(pk=move.pk).values_list("export_attempt", flat=True).first()
            if not hold_freeze_of(move.makerspace_id, earlier):
                raise MoveConflict("move_export_finishing", gettext(
                    "The last export of this space is still finishing. Try again in a few minutes."))
            locked = _locked(move, Status.APPROVED, Status.FAILED)
            release_run_of(locked.makerspace_id, earlier)  # the new attempt replaces the only name it had
            assert_write_allowed(locked.makerspace_id)  # the claim is a space write, like every other move step
            locked.status, locked.recipient_fingerprint, locked.failure_code = Status.EXPORTING, fingerprint, ""
            locked.export_attempt = attempt = uuid.uuid4()
            locked.save(update_fields=["status", "recipient_fingerprint", "failure_code", "export_attempt", "updated_at"])
            audit.record(actor, "selfhost_move.export_started", makerspace=locked.makerspace, target=locked,
                         meta={"status": locked.status, "recipient_fingerprint": fingerprint})
            transaction.on_commit(lambda: _dispatch(locked.pk, value, actor.pk, attempt), robust=True)
    except IntegrityError:
        raise MoveConflict("move_request_exists", gettext("This space already has another open move request.")) from None
    return locked


def _dispatch(move_id, recipient, actor_id, attempt):
    from .tasks import run_selfhost_move_export_task
    run_selfhost_move_export_task.delay(str(move_id), recipient, actor_id, attempt=str(attempt))


def export_output_path(move_id, attempt):
    """Each attempt writes its own file, so a slow earlier attempt cannot replace or delete a later one's.

    The interrupted-export sweep removes the same path, so both must name it here."""
    name = f"{move_id}-{attempt}.tar.age" if attempt else f"{move_id}.tar.age"
    return Path(settings.BACKUP_OPS_DIR, "selfhost-moves", name)


def run_export(move_id, recipient, actor_id, attempt=None):
    """Run one export attempt; a superseded or swept attempt changes nothing (decision P6-F6)."""
    from apps.accounts.models import User
    from .admission import approve_closure, compute_pending_closure
    from .archive_envelope import build_tenant_migration_archive

    move = SelfHostMoveRequest.objects.select_related("makerspace").filter(pk=move_id).first()
    if move is None:
        return None
    attempt = uuid.UUID(str(attempt)) if attempt else None
    if move.status != Status.EXPORTING or move.export_attempt != attempt:
        return move
    actor, claimed = None, []
    output = export_output_path(move.pk, attempt)
    try:
        actor = User.objects.get(pk=actor_id)
        _require_superadmin(actor)
        require_window_still_open(actor, move.makerspace_id)  # before the space is frozen
        # Refuse a retired platform key before approving the closure or writing anything.
        platform = platform_move_recipient()
        output.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        output.unlink(missing_ok=True)
        closure = compute_pending_closure(move.makerspace)
        approval = approve_closure(actor=actor, makerspace=move.makerspace, digest=closure["digest"], decisions=[
            {"user_id": item["id"], "approved": True} for item in closure["identities"]])
        _path, _manifest, digest = build_tenant_migration_archive(
            move.makerspace, output, actor=actor, disclosure_approval=approval,
            recipient=[recipient, platform], gate_owner_id=attempt, on_claim=claimed.append)
    except User.DoesNotExist:
        output.unlink(missing_ok=True)
        return _finish(move.pk, None, failure="actor_missing", attempt=attempt)
    except Exception as exc:
        output.unlink(missing_ok=True)
        return _finish(move.pk, actor, failure=getattr(exc, "code", None) or "export_failed", attempt=attempt,
                       claimed=claimed)
    try:
        return _finish(move.pk, actor, path=str(output), digest=digest, attempt=attempt, claimed=claimed)
    except SelfHostMoveRequest.DoesNotExist:
        output.unlink(missing_ok=True)
        return None


def _finish(move_id, actor, *, path="", digest="", failure="", attempt=None, claimed=()):
    """Record the outcome. A failed or dropped attempt ends its own write freeze in the same step."""
    from .gate_locks import acquire_exclusive
    from .source_gate_release import release_failed_run

    with transaction.atomic():
        for lease in claimed:
            acquire_exclusive(lease.makerspace_id)
        move = lock_related_makerspaces(
            SelfHostMoveRequest.objects.select_related('makerspace')
            .filter(pk=move_id), role="lock_only",
        ).select_for_update(of=('self',)).get()
        if move.status != Status.EXPORTING or move.export_attempt != attempt:
            # Swept as interrupted, or superseded by a newer attempt: keep its state, drop this file.
            if path:
                Path(path).unlink(missing_ok=True)
            for lease in claimed:
                release_failed_run(lease, actor=actor)
            return move
        move.status = Status.FAILED if failure else Status.EXPORTED
        move.artifact_path, move.artifact_sha256 = path, digest
        move.failure_code, move.exported_at = str(failure)[:48], None if failure else timezone.now()
        move.save(update_fields=["status", "artifact_path", "artifact_sha256", "failure_code", "exported_at",
                                 "updated_at"])
        if failure:
            audit.record(actor, "selfhost_move.export_failed", makerspace=move.makerspace, target=move,
                         meta={"status": move.status, "failure_code": move.failure_code})
            for lease in claimed:
                release_failed_run(lease, actor=actor)
        else:
            audit.record(actor, "selfhost_move.exported", makerspace=move.makerspace, target=move,
                         meta={"status": move.status, "artifact_sha256": digest})
    from .selfhost_move_notifications import notify_status
    notify_status(move)
    return move


def discard_artifact(actor, move):
    _require_superadmin(actor)
    with transaction.atomic():
        lock_makerspaces((move.makerspace_id,), role="lock_only")
        locked = SelfHostMoveRequest.objects.select_for_update().get(pk=move.pk)
        _delete_artifact(locked, actor, makerspace=locked.makerspace)
    return locked


def _delete_artifact(move, actor, *, makerspace=None):
    if not move.artifact_path:
        return False
    path_digest = hashlib.sha256(move.artifact_path.encode()).hexdigest()
    Path(move.artifact_path).unlink(missing_ok=True)
    move.artifact_path = ""
    move.save(update_fields=["artifact_path", "updated_at"])
    audit.record(actor, "selfhost_move.artifact_discarded", makerspace=makerspace,
                 target=move, meta={"path_sha256": path_digest})
    return True


def sweep_selfhost_move_artifacts(*, now=None):
    days = settings.SELFHOST_MOVE_ARTIFACT_RETENTION_DAYS
    if days <= 0:
        return 0
    cutoff = (now or timezone.now()) - timedelta(days=days)
    expired = SelfHostMoveRequest.objects.filter(
        status__in=(Status.EXPORTED, Status.FAILED), updated_at__lte=cutoff,
    ).exclude(artifact_path="")
    removed = 0
    for move_id, space_id in expired.order_by("pk").values_list("pk", "makerspace_id").iterator(chunk_size=100):
        with transaction.atomic():
            if lock_makerspace_rows((space_id,), role="lock_only").first() is None:
                continue
            move = expired.select_for_update().filter(pk=move_id).first()
            if move is not None:
                removed += _delete_artifact(move, None)
    return removed


def purge_selfhost_move_artifacts(makerspace, actor):
    """The purge caller holds the makerspace lock before cascading move rows."""
    moves = lock_audited_rows(SelfHostMoveRequest.objects.filter(makerspace=makerspace), role="lock_only").exclude(
        artifact_path="",
    ).order_by("pk")
    for move in moves.iterator(chunk_size=100):
        _delete_artifact(move, actor)


def _require_superadmin(actor):
    from .services_import_job import _require_superadmin as require
    require(actor)
