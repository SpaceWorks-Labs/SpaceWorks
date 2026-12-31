"""Retain deletion authority for report files independently of schedule state."""

from contextlib import contextmanager
from datetime import timedelta

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone

from apps.core.lock_order import lock_makerspace_rows, lock_makerspaces
from apps.audit import services as audit
from apps.makerspaces.models import Makerspace
from apps.operations.cloud_jobs import bounded
from apps.operations.models_report_schedules import ReportDelivery, ReportFileCleanup, ReportSchedule
from apps.operations.report_delivery_mail import WAIT_LIMIT, give_up
from apps.operations.report_delivery_storage import delete_report_object
from apps.operations.sweep_isolation import keep_going
from apps.space_controls.write_policy import fanout_context
from apps.tenant_migration.gate_errors import SourceMigrationGateClosed
from apps.tenant_migration.gate_runtime import boundary_tenant_write, fanout_tenant_write
from apps.tenant_rls.context import tenant_context


def queue_report_file(makerspace, object_key, now):
    if object_key:
        return ReportFileCleanup.objects.get_or_create(
            object_key=object_key,
            defaults={"source_makerspace_id": makerspace.pk if makerspace else None, "next_attempt_at": now},
        )
    return None, False


@contextmanager
def report_file_write(space_id, operation):
    if space_id is None:
        with transaction.atomic():
            yield
    else:
        with (fanout_context(operation), boundary_tenant_write(space_id),
              tenant_context(space_id, label=operation), transaction.atomic()):
            yield


@transaction.atomic
def delete_schedule(actor, schedule):
    lock_makerspaces((schedule.makerspace_id,), role="write")
    schedule = get_object_or_404(ReportSchedule.objects.select_for_update(),
                                 pk=schedule.pk, makerspace_id=schedule.makerspace_id)
    now = timezone.now()
    makerspace = schedule.makerspace
    receipt_ids = []
    # Delivery rows first, then the file keys: retention takes them in this order, so the two cannot deadlock.
    held = list(schedule.deliveries.select_for_update(of=("self",)).order_by("pk"))
    for key in (row.object_key for row in held if row.object_key):
        receipt, _ = queue_report_file(makerspace, key, now)
        receipt_ids.append(receipt.pk)
    audit.record(actor, "report_schedule.deleted", makerspace=makerspace, target=schedule,
                 meta={"schedule_id": schedule.pk, "report_key": schedule.report_key})
    schedule.delete()
    if receipt_ids:
        transaction.on_commit(lambda: _delete_scheduled_files(receipt_ids), robust=True)


def _delete_scheduled_files(receipt_ids):
    now = timezone.now()
    due = ReportFileCleanup.objects.filter(pk__in=receipt_ids, next_attempt_at__lte=now)
    counts = {"skipped": 0}
    for receipt in due:
        _delete_one(receipt, now, counts, delete_report_object)


def sweep_report_files(now, limit=100, *, delete_object=delete_report_object):
    queued = ReportFileCleanup.objects.values("object_key")
    # An archived space's files expire like any other's; the write gate below skips a paused or moved space.
    expired = ReportDelivery.objects.filter(expires_at__lte=now).exclude(status=ReportDelivery.Status.WAITING, created_at__gt=now - WAIT_LIMIT,
    ).exclude(object_key__in=queued).exclude(object_key="").select_related("schedule__makerspace").order_by("pk")
    counts = {"skipped": 0}
    attempted = 0
    for delivery in bounded.page(expired, "report-expired-files"):
        with keep_going("report_delivery_retention", delivery_id=delivery.pk), fanout_tenant_write(
            delivery.schedule.makerspace_id, operation="report_delivery_retention", counts=counts,
        ) as admitted:
            if not admitted:
                continue
            _queue_expired_file(delivery, now)
            attempted += 1
        if not bounded.active() and attempted >= limit:
            break

    due = ReportFileCleanup.objects.filter(next_attempt_at__lte=now).order_by("next_attempt_at", "pk")
    attempted = 0
    for receipt in bounded.page(due, "report-file-cleanup"):
        with keep_going("report_file_cleanup", receipt_id=receipt.pk):
            attempted += _delete_one(receipt, now, counts, delete_object)
        if not bounded.active() and attempted >= limit:
            break


def _delete_one(receipt, now, counts, delete_object):
    try:
        with report_file_write(receipt.source_makerspace_id, "report_delivery_retention"):
            _finish_cleanup(receipt, delete_object(receipt.object_key) is not False, now)
    except SourceMigrationGateClosed:
        counts["skipped"] += 1
        return False
    return True


@transaction.atomic
def _queue_expired_file(delivery, now):
    makerspace = delivery.schedule.makerspace
    give_up(delivery)
    _, created = queue_report_file(makerspace, delivery.object_key, now)
    if created:
        audit.record(None, "report_schedule.file_cleanup_queued", makerspace=makerspace, target=delivery)


@transaction.atomic
def _finish_cleanup(receipt, deleted, now):
    # An archived space owes the deletion too, and a file can outlive its space.
    owners = tuple(Makerspace.objects.filter(pk=receipt.source_makerspace_id).values_list("pk", flat=True))
    list(lock_makerspace_rows(owners, role="write", no_key=True, archived_cleanup=owners))
    current = ReportFileCleanup.objects.select_for_update().filter(
        pk=receipt.pk, next_attempt_at__lte=now,
    ).first()
    if current is None:
        return
    makerspace = Makerspace.objects.filter(pk=current.source_makerspace_id).first() if current.source_makerspace_id else None
    if deleted:
        ReportDelivery.objects.filter(
            schedule__makerspace_id=current.source_makerspace_id, object_key=current.object_key,
        ).update(object_key="")
        audit.record(None, "report_schedule.file_removed", makerspace=makerspace, target=current)
        current.delete()
    else:
        current.next_attempt_at = now + timedelta(minutes=15)
        current.save(update_fields=["next_attempt_at"])
        audit.record(None, "report_schedule.file_cleanup_failed", makerspace=makerspace, target=current,
                     meta={"error_code": "storage_unavailable"})
