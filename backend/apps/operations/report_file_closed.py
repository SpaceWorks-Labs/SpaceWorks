"""Expired scheduled-report files of a space that is frozen or moved away, which the write gate refuses.

Like its expired report exports: the file is deleted, then the delivery's key and the cleanup locator, with one
audit entry. A freeze that is still renewed waits for its switch-over first. Export jobs' files are theirs.
"""
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.audit.services import record
from apps.core.lock_order import lock_makerspace
from apps.evidence.storage import StorageUnavailable
from apps.tenant_migration.models_source_gate import SourceMigrationGate
from apps.tenant_rls.context import tenant_context

from .cloud_jobs import bounded, rotation
from .models_report_exports import ReportExportJob
from .models_report_schedules import ReportDelivery, ReportFileCleanup
from .report_delivery_mail import WAIT_LIMIT
from .report_delivery_storage import delete_report_object
from .report_export_closed import CLOSED, still_closed
from .sweep_isolation import keep_going


def _closed_spaces(now):
    waiting = Q(state="quiesced", lease_expires_at__gt=now)
    return SourceMigrationGate.objects.filter(state__in=CLOSED).exclude(waiting).values("makerspace_id")


def sweep_closed_report_files(now):
    spaces = _closed_spaces(now)
    receipts = ReportFileCleanup.objects.filter(
        next_attempt_at__lte=now, source_makerspace_id__in=spaces,
    ).exclude(object_key__in=ReportExportJob.objects.values("object_key")).order_by("pk")
    page = rotation.turn(receipts, "closed-report-receipts", 100)
    for receipt in bounded.page(page, "closed-report-receipts"):
        with keep_going("report_closed_file_cleanup", receipt_id=receipt.pk):
            retire_closed_file(receipt.source_makerspace_id, receipt.object_key)

    # Deliveries whose file was never queued: the ordinary sweep passes a closed space by.
    unqueued = ReportDelivery.objects.filter(
        schedule__makerspace_id__in=spaces, expires_at__lte=now,
    ).exclude(status=ReportDelivery.Status.WAITING, created_at__gt=now - WAIT_LIMIT).exclude(object_key="").exclude(
        object_key__in=ReportFileCleanup.objects.values("object_key"),
    ).select_related("schedule").order_by("pk")
    page = rotation.turn(unqueued, "closed-report-deliveries", 100)
    for delivery in bounded.page(page, "closed-report-deliveries"):
        with keep_going("report_closed_delivery_retention", delivery_id=delivery.pk):
            retire_closed_file(delivery.schedule.makerspace_id, delivery.object_key)


def retire_closed_file(space_id, object_key):
    """Look again under the locks, then delete. A file the storage kept keeps its rows, and the run says it failed."""
    with tenant_context(space_id, label="report_delivery_retention"), transaction.atomic():
        space = lock_makerspace(space_id, role="lock_only", no_key=True)
        if not still_closed(space_id):
            return
        now = timezone.now()
        # Delivery rows before the locator, the order schedule deletion takes them in.
        deliveries = ReportDelivery.objects.filter(schedule__makerspace=space, object_key=object_key)
        rows = list(deliveries.select_for_update(of=("self",)).order_by("pk"))
        receipt = ReportFileCleanup.objects.select_for_update().filter(object_key=object_key).first()
        if receipt is None and not rows:
            return  # another run retired it
        if receipt is not None and receipt.next_attempt_at > now:
            return
        if deliveries.filter(Q(expires_at__gt=now) | Q(
                status=ReportDelivery.Status.WAITING, created_at__gt=now - WAIT_LIMIT)).exists():
            return  # a link to it was extended, or a mail still waits
        if delete_report_object(object_key) is False:
            raise StorageUnavailable("The expired report file was not deleted.")
        deliveries.update(object_key="")
        record(None, "report_schedule.file_removed", makerspace=space, target=receipt or rows[0])
        if receipt is not None:
            receipt.delete()
