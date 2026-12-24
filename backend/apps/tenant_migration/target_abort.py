"""Sign the abort of an import that created no space, so its source can always be reopened.

The receipt promises that this import never goes live here, so it is signed only when nothing can
still bring it to life: a running import is refused, and any other is set to ABANDONED under its row
lock first. ``claim_import_job``, staging, the upload and ``--retry`` all refuse that status.
"""

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext

from apps.audit import services as audit

from . import target_state
from .models_import_job import TenantImportJob
from .models_protocol import MigrationPairing, MigrationReceipt, ReceiptConsumption
from .protocol_errors import TransitionConflictError
from .receipts import issue_local_receipt, persisted_envelope

RUNNING = (TenantImportJob.Status.MATERIALIZING, TenantImportJob.Status.FINALIZING)


@transaction.atomic
def abort_unfinished_import(*, pairing, actor):
    """End the import this pairing names and return its one signed abort receipt.

    The import row may be missing: an expired one was deleted before its pairing was made. Its
    number is never given out again, so the promise holds then too.
    """
    pairing = MigrationPairing.objects.select_for_update().get(pk=pairing.pk)
    job = TenantImportJob.objects.select_for_update().filter(pk=pairing.migration_id).first()
    existing = MigrationReceipt.objects.filter(
        pairing=pairing, operation=MigrationReceipt.Operation.TARGET_ABORT, issued_here=True,
    ).first()
    if existing is not None:
        return persisted_envelope(existing)
    _require_never_live(pairing, job)
    if job is not None and job.status != TenantImportJob.Status.ABANDONED:
        job.status = TenantImportJob.Status.ABANDONED
        job.terminal_at = job.terminal_at or timezone.now()
        job.save(update_fields=("status", "terminal_at", "updated_at"))
    receipt = issue_local_receipt(pairing, MigrationReceipt.Operation.TARGET_ABORT)
    audit.record(
        actor, "tenant_migration.target_aborted", target=receipt,
        meta={
            "migration_id": str(receipt.migration_id),
            "receipt_id": str(receipt.receipt_id),
            "signer_fingerprint": receipt.signer_fingerprint,
            "source_deployment_id": receipt.source_deployment_id,
            "target_deployment_id": receipt.target_deployment_id,
            "format_version": receipt.format_version,
            "outcome": "aborted",
        },
    )
    return persisted_envelope(receipt)


def _require_never_live(pairing, job):
    if job is not None:
        # The source fields stay empty when staging failed, so the number and the archive identify it.
        if job.source_archive_digest != pairing.archive_digest:
            raise TransitionConflictError(gettext("The import job does not match the pairing."))
        if job.status in RUNNING or job.target_makerspace_id is not None:
            raise TransitionConflictError(gettext(
                "This import is running now. Wait until it has finished or failed, then try again."))
    activated = ReceiptConsumption.objects.filter(
        receipt__pairing=pairing, purpose=ReceiptConsumption.Purpose.ACTIVATE_TARGET,
    ).exists()
    # A hand-carried copy of the same archive activates itself, without a pairing.
    live_copy = TenantImportJob.objects.filter(
        Q(target_makerspace__lifecycle_state=target_state.ACTIVE)
        | Q(target_makerspace__lifecycle_state=target_state.IMPORTING, run_request__offline=True),
        source_archive_digest=pairing.archive_digest,
    ).exists()
    if activated or live_copy:
        raise TransitionConflictError(gettext(
            "A space from this archive is active on this server or can still become active, so its move cannot be aborted."))
