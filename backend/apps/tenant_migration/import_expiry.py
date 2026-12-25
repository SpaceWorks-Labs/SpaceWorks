"""What expiry leaves of an import that a pairing names.

The source of such an import may already be retired, and only this server can sign the receipt that
reopens it. The archive and the per-person decisions go at expiry as for any import; the row itself
stays, as given up, until its abort receipt exists.
"""

from django.db.models import BooleanField, Exists, ExpressionWrapper, OuterRef, Q
from django.utils.translation import gettext

from .archive_retention import schedule_import_archive_unlink
from .models_import_job import TenantImportJob
from .models_protocol import DeploymentSigningKey, MigrationPairing, MigrationReceipt, ReceiptConsumption

GIVEN_UP = Q(status__in=TenantImportJob.TERMINAL_STATUSES, archive_path="")


def awaiting_abort_receipt():
    """Matches an import that a pairing names while no abort receipt was signed for it."""
    signed = MigrationReceipt.objects.filter(
        pairing=OuterRef("pk"), operation=MigrationReceipt.Operation.TARGET_ABORT, issued_here=True)
    return Exists(MigrationPairing.objects.filter(~Exists(signed), migration_id=OuterRef("pk")))


def with_abort_state(pairings):
    """What the switch-over screen needs to offer the receipt, also when the import is not listed any more."""
    signed = MigrationReceipt.objects.filter(
        pairing=OuterRef("pk"), operation=MigrationReceipt.Operation.TARGET_ABORT, issued_here=True)
    here = DeploymentSigningKey.objects.values_list("deployment_id", flat=True).first()
    return pairings.annotate(
        abort_signed=Exists(signed),
        activated_here=Exists(ReceiptConsumption.objects.filter(
            receipt__pairing=OuterRef("pk"), purpose=ReceiptConsumption.Purpose.ACTIVATE_TARGET)),
        target_here=ExpressionWrapper(Q(target_deployment_id=str(here or "")), output_field=BooleanField()))


def give_up(job, now):
    """Drop the archive and the personal decisions of an expired import, but keep its row."""
    if job.status not in TenantImportJob.TERMINAL_STATUSES:
        job.status = TenantImportJob.Status.ABANDONED
        job.failure_code = "expired"
        job.failure_detail = gettext("The import expired before it was run.")
        job.terminal_at = now
    archive_path, job.archive_path = job.archive_path, ""
    job.identity_decisions.all().delete()
    job.save(update_fields=(
        "status", "failure_code", "failure_detail", "terminal_at", "archive_path", "updated_at"))
    if archive_path:
        schedule_import_archive_unlink(archive_path, job.pk)
