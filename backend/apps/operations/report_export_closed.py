"""Expired report exports of a space that is frozen or moved away, which the write gate refuses.

The file is deleted, then its row and cleanup locator, with one audit entry: source housekeeping, like the
expired data export of such a space. A freeze that is still renewed waits for its switch-over first.
"""
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.audit.services import record
from apps.core.lock_order import lock_makerspace
from apps.evidence.storage import StorageUnavailable
from apps.tenant_migration.models_source_gate import SourceMigrationGate
from apps.tenant_rls.context import tenant_context

from .models_report_exports import ReportExportJob
from .models_report_schedules import ReportFileCleanup
from .report_delivery_storage import delete_report_object

CLOSED = ("draining", "quiesced", "migrated_out")
GATE = "makerspace__source_migration_gate__"


def behind_closed_gate():
    return Q(**{GATE + "state__in": CLOSED})


def closed_expired_jobs(now):
    waiting = Q(**{GATE + "state": "quiesced", GATE + "lease_expires_at__gt": now})
    return ReportExportJob.objects.filter(behind_closed_gate(), expires_at__lte=now).exclude(waiting).order_by("pk")


def still_closed(space_id):
    """Lock the gate row and read it again: the space was chosen a while ago. Call after the space's row lock."""
    return SourceMigrationGate.objects.select_for_update().filter(makerspace_id=space_id, state__in=CLOSED).exclude(
        state="quiesced", lease_expires_at__gt=timezone.now()).first() is not None


def retire_closed_export(job):
    """A file the storage kept keeps its row, and the run says it failed."""
    with tenant_context(job.makerspace_id, label="report_delivery_retention"), transaction.atomic():
        space = lock_makerspace(job.makerspace_id, role="lock_only", no_key=True)
        if not still_closed(space.pk):
            return
        locked = ReportExportJob.objects.select_for_update(skip_locked=True).filter(
            pk=job.pk, makerspace=space, expires_at__lte=timezone.now()).first()
        if locked is None:
            return
        if delete_report_object(locked.object_key) is False:
            raise StorageUnavailable("The expired report file was not deleted.")
        ReportFileCleanup.objects.filter(object_key=locked.object_key).delete()
        record(None, "report.export_expired", makerspace=space, target=locked)
        locked.delete()
