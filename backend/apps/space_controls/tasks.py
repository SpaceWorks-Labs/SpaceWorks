"""Space-control beat work (#185): scheduled archive/purge with reminders, and the
announcement emails. Each step is bounded and catches its own failure so one space can
never stop the sweep for the others."""

import logging
from datetime import timedelta

from celery import shared_task
from django.db import transaction
from django.db.models import Q

from apps.audit import services as audit
from django.utils import timezone

logger = logging.getLogger(__name__)
BATCH = 50


def run_schedules(now=None):
    from .models import SpaceControlState
    from .schedule_mail import reminder_filter, send_reminder
    from .services_schedule import run_archive, run_purge

    now = now or timezone.now()
    counts = {"archived": 0, "purged": 0, "reminded": 0, "failed": 0}
    eligible = SpaceControlState.objects.filter(Q(schedule_retry_at__isnull=True) | Q(schedule_retry_at__lte=now))
    due_archives = eligible.filter(archive_on__lte=now).order_by("archive_on", "pk")[:BATCH]
    for state in list(due_archives):
        counts["archived"] += _step(lambda pk: run_archive(pk, now), state, counts, now, "archive")
    upcoming = eligible.filter(reminder_filter(now)).order_by("pk")[:BATCH * 4]
    for state in upcoming:
        counts["reminded"] += _step(lambda _id, row=state: send_reminder(row, now), state, counts, now, "reminder")
    due_purges = eligible.filter(purge_due_at__lte=now).order_by("purge_due_at", "pk")[:BATCH]
    for state in list(due_purges):
        counts["purged"] += _step(lambda pk: run_purge(pk, now), state, counts, now, "purge")
    logger.info("space_control_schedules_swept", extra=counts)
    return counts


def _step(callable_, state, counts, now, step):
    try:
        return int(bool(callable_(state.pk)))
    except Exception:
        counts["failed"] += 1
        logger.exception("space_control_schedule_step_failed", extra={"control_state_id": state.pk, "step": step})
        try:
            _record_schedule_failure(state, now, step)
        except Exception:
            logger.exception("space_control_schedule_failure_record_failed", extra={"control_state_id": state.pk})
        return 0


@transaction.atomic
def _record_schedule_failure(state, now, step):
    from apps.core.lock_order import lock_makerspaces
    from .models import SpaceControlState

    lock_makerspaces((state.makerspace_id,), role="lock_only")
    row = SpaceControlState.objects.select_for_update().filter(
        pk=state.pk, archive_on=state.archive_on, purge_due_at=state.purge_due_at,
        scheduled_at=state.scheduled_at,
    ).first()
    if row is None or (row.schedule_retry_at and row.schedule_retry_at > now):
        return
    row.schedule_failures = min(row.schedule_failures + 1, 8)
    row.last_schedule_error_at = now
    row.schedule_retry_at = now + timedelta(minutes=2 ** row.schedule_failures)
    row.save(update_fields=["schedule_failures", "last_schedule_error_at", "schedule_retry_at"])
    audit.record(None, "space_control.schedule_failed", makerspace=row.makerspace, target=row.makerspace,
                 meta={"step": step, "retry_at": row.schedule_retry_at.isoformat()})


@shared_task(name="apps.space_controls.tasks.run_space_schedules_task")
def run_space_schedules_task():
    return run_schedules()


@shared_task(name="apps.space_controls.tasks.send_announcement_emails_task")
def send_announcement_emails_task():
    from .announcements import send_due_emails

    return send_due_emails()
