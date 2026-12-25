"""Target side of a self-host move: import one PORTABLE archive on a fresh install (#128 C-23).

The operator copied the encrypted archive (made with this server's
``TENANT_MIGRATION_AGE_RECIPIENT`` as the one-shot key) and its SHA-256 from the source
superadmin. This runs the ORDINARY import pipeline, in order, as this server's superadmin:
admission (``accept_import_upload``) -> staging (decrypt, format and digest checks) ->
identity decisions -> claim -> materialization and finalization -> activation.

Identity decisions default to creating every person (a fresh server has nobody to link);
staff therefore keep their staff roles ACTIVE and everyone keeps their sign-in from U-D's
credential block (#137 Q-B1, #160). An email this server already holds refuses the
import (#160(3)): pass ``decisions`` naming the person to link instead. Activation uses the
same object verification and readiness gates as a paired cutover, without the pairing
receipt a file handed over offline cannot carry.
"""
import os
import shutil
import uuid
from pathlib import Path

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext

from apps.core.lock_order import lock_makerspace
from apps.audit import services as audit

from .archive_abort import lock_archive, refuse_aborted_archive
from .import_run_lock import import_run_lock
from .models_import_job import ImportIdentityDecision, TenantImportJob
from .second_copy import refuse_second_copy

Resolution = ImportIdentityDecision.IdentityResolution
Disposition = ImportIdentityDecision.MembershipDisposition


class SelfHostImportError(RuntimeError):
    def __init__(self, code, detail):
        self.code = code
        super().__init__(detail)


def default_decisions(job):
    """Create everybody; refuse once, naming every entry whose address an account here already has."""
    from .archive_stream import PortableArchive
    from .decisions_check import address_problems, refuse, signs_in_ids
    from .import_staging import decrypted_archive
    from .services_import_staging import rows_archive_path

    rows_path = rows_archive_path(job)
    with decrypted_archive(rows_path, require_carried_keys=str(rows_path) == job.archive_path) as (root, _carried):
        portable = PortableArchive(root)
        users = list(portable.rows("accounts.User"))
        signs_in = signs_in_ids(portable)
    problems = address_problems([row for row in users if str(row["id"]) in signs_in])
    if problems:
        refuse(problems)
    return [{"source_user_id": str(row["id"]), "identity_resolution": Resolution.CREATE_WALK_IN,
             "membership_disposition": Disposition.IMPORT_MEMBERSHIP} for row in users]


def unfinished(job):
    """The error for a run that stopped, naming the next step for its state."""
    reason = job.failure_detail or gettext("The import has not finished.")
    if job.target_makerspace_id is None and job.status == TenantImportJob.Status.FAILED:
        return SelfHostImportError(job.failure_code or "import_failed", reason)
    return SelfHostImportError(job.failure_code or "import_unfinished", "%s %s" % (reason, gettext(
        "Wait 15 minutes, then run this command again with the same archive and --retry %(job)s. "
        "The source space is not affected.") % {"job": job.pk}))


def import_selfhost_move(actor, archive, sha256, *, slug=None, decisions=None, activate=True, announce=None):
    from .services_import_job import _require_superadmin, claim_import_job, run_import_job, submit_identity_decisions
    from .services_import_staging import accept_import_upload, stage_import_job
    from .target_creation import validate_target_identity

    _require_superadmin(actor)
    refuse_aborted_archive(sha256)
    refuse_second_copy(sha256)
    if decisions is not None:
        from .decisions_check import checked_decisions

        decisions = checked_decisions(decisions, archive, sha256)
    target_identity = validate_target_identity({"slug": slug} if slug is not None else {})
    root = Path(settings.BACKUP_OPS_DIR, "tenant-imports")
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    copy = root / f"{uuid.uuid4()}.tar.age"
    fd = os.open(copy, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as destination, Path(archive).open("rb") as source:
            shutil.copyfileobj(source, destination, 1024 * 1024)
        job = accept_import_upload(actor=actor, archive_path=copy, size=copy.stat().st_size,
                                   source_archive_digest=sha256, expires_at=timezone.now() + timezone.timedelta(
                                       seconds=settings.DATA_EXPORT_RETENTION_SECONDS))
    except BaseException:
        copy.unlink(missing_ok=True)
        raise
    if announce is not None:
        announce(job.pk)
    job = stage_import_job(job.pk, actor_id=actor.pk)
    if job.status == TenantImportJob.Status.FAILED:
        raise SelfHostImportError(job.failure_code or "invalid_archive", job.failure_detail or "Staging failed.")
    refuse_second_copy(sha256, job=job)  # now the source space is known too
    if job.status == TenantImportJob.Status.AWAITING_IDENTITY:
        decisions = decisions or default_decisions(job)
        job = submit_identity_decisions(actor=actor, job=job, decisions=decisions)
    job = claim_import_job(actor=actor, job=job, target_identity=target_identity, offline=True)
    try:
        job = run_import_job(job.pk, actor_id=actor.pk, target_identity=target_identity)
    except Exception as exc:
        job.refresh_from_db()
        if job.target_makerspace_id is None:
            raise
        raise unfinished(job) from exc
    if job.status != TenantImportJob.Status.COMPLETED:
        raise unfinished(job)
    if activate:
        _activate(job)
    job.refresh_from_db()
    audit.record(actor, "selfhost_move.imported", makerspace=job.target_makerspace, target=job, meta={
        "status": "active" if activate else "importing", "source_archive_digest": sha256,
        "people": len(decisions or [])})
    return job


def import_running():
    return SelfHostImportError("import_running", gettext("This import is running now. Try again in a few minutes."))


def _activate(job):
    """Switch the space on. The cleanup deletes files under the same lock, so never between check and switch."""
    with import_run_lock(job.pk) as lock:
        if not lock.acquired:
            raise import_running()
        _activate_locked(job)


def _activate_locked(job):
    from . import target_state
    from .object_import import delete_staging_objects
    from .object_verification import verify_import_objects
    from .target_cutover import _require_activation_ready

    job = TenantImportJob.objects.select_related("target_makerspace").get(pk=job.pk)
    verify_import_objects(job)
    _require_activation_ready(job)
    with transaction.atomic():
        from apps.makerspaces.loan_context_generations import rotate
        lock_archive(job.source_archive_digest)
        refuse_aborted_archive(job.source_archive_digest)
        target = lock_makerspace(job.target_makerspace_id, role="lock_only")
        from apps.data_export.loan_context_integrity import validate_loan_context_import
        validate_loan_context_import(target.pk)
        rotate(target)
        if target_state.transition_target(job.target_makerspace_id, target_state.IMPORTING, target_state.ACTIVE) != 1:
            raise SelfHostImportError("not_importing", "The imported space is not waiting for activation.")
    delete_staging_objects(job)
