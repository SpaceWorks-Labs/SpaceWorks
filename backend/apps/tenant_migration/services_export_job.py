"""Source-superadmin lifecycle for encrypted tenant migration exports."""

import os
import tempfile
import uuid
import logging
from contextlib import nullcontext
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext

from apps.core.lock_order import lock_makerspace
from apps.audit import services as audit
from apps.backup.age_recipients import canonical_recipient
from apps.accounts.models import User
from apps.data_export import services as export_services, storage
from apps.data_export.models import DataExportJob
from apps.data_export.types import Fidelity
from apps.makerspaces import limits

from .admission import compute_pending_closure, validate_snapshot_approval
from .archive_envelope import build_tenant_migration_archive
from .cutover_authority import EXPORT_AGAIN, manifest_authority
from .export_failure import failure_of, tell_export_failed
from .gate_errors import SourceMigrationOwnershipError
from .gate_locks import acquire_exclusive
from .gate_runtime import source_archive_write
from .models_protocol import DisclosureClosureApproval, TenantMigrationExportJob
from .models_source_gate import SourceMigrationGate
from .move_window import MoveWindowClosed, require_window_still_open
from .preflight import check_server_can_move
from .protocol_errors import (
    ClosureAdmissionError,
    ClosureChangedError,
    TransitionConflictError,
)
from . import source_gate
from .source_gate_release import record_after_release, release_failed_run

logger = logging.getLogger(__name__)


def create_migration_export_job(*, actor, makerspace, approval, target_age_recipient):
    _require_superadmin(actor)
    try:
        recipient = canonical_recipient(target_age_recipient)
    except ValidationError as exc:
        raise ValidationError(exc.messages[0], code="recipient_key_invalid") from None
    check_server_can_move(makerspace)  # cheap checks; the job scans the rows
    current = compute_pending_closure(makerspace)
    validate_snapshot_approval(approval, current["identities"])
    now, job_id = timezone.now(), uuid.uuid4()
    with transaction.atomic():
        locked = lock_makerspace(makerspace.pk, role="write")
        approval = DisclosureClosureApproval.objects.select_for_update().get(pk=approval.pk)
        if approval.makerspace_id != locked.pk or approval.revoked_at is not None:
            raise ClosureChangedError("The disclosure approval is not active for this tenant.")
        limits.check_quota(locked, "data_exports", adding=1)
        job = DataExportJob.objects.create(
            id=job_id,
            makerspace=locked,
            requested_by=actor,
            fidelity=Fidelity.PORTABLE.value,
            object_key=f"tenant-migrations/{locked.pk}/{job_id}.tar.age",
            expires_at=now + timedelta(seconds=settings.DATA_EXPORT_RETENTION_SECONDS),
        )
        TenantMigrationExportJob.objects.create(
            export_job=job,
            disclosure_approval=approval,
            closure_digest=approval.closure_digest,
            target_age_recipient=recipient,
        )
        audit.record(
            actor,
            "tenant_migration.export_requested",
            makerspace=locked,
            target=job,
            meta={
                "export_id": str(job.pk),
                "closure_digest": approval.closure_digest,
                "identity_count": len(approval.identity_ids),
                "approved_count": len(approval.approved_identity_ids),
                "format_version": 1,
            },
        )
    return job


def run_migration_export_job(job_id):
    job = export_services._claim_job(job_id)
    if job is None:
        return None
    migration = TenantMigrationExportJob.objects.select_related(
        "disclosure_approval"
    ).get(export_job=job)
    tempdir = tempfile.TemporaryDirectory(prefix="spaceworks-migration-")
    output = os.path.join(tempdir.name, "tenant-migration.tar.age")
    claimed = []
    try:
        require_window_still_open(job.requested_by, job.makerspace_id)  # before the space is frozen
        path, manifest, digest = build_tenant_migration_archive(
            job.makerspace,
            output,
            actor=job.requested_by,
            disclosure_approval=migration.disclosure_approval,
            recipient=migration.target_age_recipient,
            gate_owner_id=job.pk,  # the sweep finds the run behind an abandoned freeze by this
            on_claim=claimed.append,
        )
        size = os.path.getsize(path)
        TenantMigrationExportJob.objects.filter(export_job=job).update(
            archive_digest=digest
        )
        storage.upload_archive(job.object_key, path, "application/octet-stream")
        # The space is still frozen: only this run's own claim may record its result.
        authority = source_archive_write(
            job.makerspace_id, claimed[0].owner_id, claimed[0].fencing_token) if claimed else nullcontext()
        with authority:
            export_services._finalize_job(job.pk, manifest, size)
    except MoveWindowClosed as exc:
        _fail_and_reopen(job, DataExportJob.FailureCode.PII_ACCESS_REQUIRED, str(exc), claimed)
    except ClosureAdmissionError as exc:
        _fail_and_reopen(job, DataExportJob.FailureCode.INTEGRITY_ERROR, str(exc), claimed)
    except Exception:
        logger.exception(
            "tenant_migration_export_failed",
            extra={"job_id": str(job.pk), "makerspace_id": job.makerspace_id},
        )
        _fail_and_reopen(job, *failure_of(job), claimed)
    finally:
        tempdir.cleanup()
    tell_export_failed(job_id)
    return DataExportJob.objects.filter(pk=job_id).first()


def _fail_and_reopen(job, code, detail, claimed):
    """Record the failure and end this run's own freeze in one transaction (decision 2214)."""
    with transaction.atomic():
        if claimed:
            acquire_exclusive(job.makerspace_id)
        if claimed:
            # An export that did complete keeps its freeze: cutover needs it.
            if DataExportJob.objects.filter(pk=job.pk, status=DataExportJob.Status.AVAILABLE).exists():
                return
            # First: a frozen space refuses the write that records the failure.
            release_failed_run(claimed[0], actor=job.requested_by)
        record_after_release(
            lambda: export_services._fail_job(job, code, detail, delete_on_commit=True), job.makerspace_id)


def claim_completed_export(*, migration_export, actor):
    """Renew the lease of the gate this archive was made under, and only that gate."""
    _require_superadmin(actor)
    migration = TenantMigrationExportJob.objects.select_related(
        "export_job__makerspace"
    ).get(pk=migration_export.pk)
    export_job = migration.export_job
    if (
        export_job.status != DataExportJob.Status.AVAILABLE
        or not migration.archive_digest
    ):
        raise TransitionConflictError("The migration archive is not complete.")

    authority = manifest_authority(export_job.manifest)
    if authority is None:
        raise TransitionConflictError(
            "The migration archive has no valid source-gate authority."
        )

    # Renew only. Claiming here would close a gate that was reopened, and freeze a space
    # whose archive is already out of date.
    owner_id, fencing_token = authority
    try:
        return source_gate.heartbeat(source_gate.GateLease(
            makerspace_id=export_job.makerspace_id, owner_id=owner_id,
            fencing_token=fencing_token, state=SourceMigrationGate.State.QUIESCED,
            lease_expires_at=None,
        ))
    except (SourceMigrationGate.DoesNotExist, SourceMigrationOwnershipError) as exc:
        raise SourceMigrationOwnershipError(gettext(EXPORT_AGAIN)) from exc


def _require_superadmin(actor):
    if not (
        getattr(actor, "is_superuser", False)
        or getattr(actor, "role", None) == User.Role.SUPERADMIN
    ):
        raise PermissionError("Only a source superadmin may manage a PORTABLE export.")
