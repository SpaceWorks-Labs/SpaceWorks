"""The job flow's clock (#142 OQ-2/OQ-3/OQ-7): quote reminders and expiry, prepaid jobs
joining the queue, and pickup reminders on days 3 and 10.

Bounded per tick; every row runs inside its own skip-and-count tenant boundary. Marking
a job Not collected stays a staff action (OQ-7: a person confirms), so nothing here
ends a finished job.
"""

import logging
from datetime import timedelta

from django.db import transaction
from django.db.models import CharField, Exists, F, OuterRef, Q, Subquery
from django.db.models.functions import Cast
from django.utils import timezone

from apps.accounts import rbac
from apps.machines import job_policy
from apps.machines.models import MachineServiceRequest as Job
from apps.payments.constants import PAID_OR_WAIVED_PAYMENT_STATUSES

logger = logging.getLogger(__name__)
LIMIT = 200


def _rows(queryset, turn, *ordering):
    # Only spaces with job requests switched on (#183B), read through the registry helpers
    # so a tombstoned app or an off parent module counts as off too.
    from apps.makerspaces.scheduled_scope import live_space_ids
    from apps.operations.cloud_jobs import rotation
    rows = rbac.scope_for_scheduled_work(queryset.filter(makerspace_id__in=live_space_ids(job_policy.JOB_REQUESTS)))
    # Without an order of its own, a pass takes the next rows in turn: jobs that keep failing hold nobody back.
    # With one, all are listed and `_each` ends after LIMIT of them were worked on.
    return rows.order_by(*ordering, "pk") if ordering else rotation.turn(rows, f"machine-job:{turn}", LIMIT)


def _each(rows, operation, counts, work):
    from apps.operations.cloud_jobs import bounded
    from apps.tenant_migration.gate_runtime import fanout_tenant_write
    tried, closed = 0, set()
    for row in bounded.page(rows, f"machine-job-flow:{operation}"):
        if tried >= LIMIT:
            break
        if row.makerspace_id in closed:  # it refused in this run: asked once, not once per job
            counts["skipped"] = counts.get("skipped", 0) + 1
            continue
        closed.add(row.makerspace_id)  # until its gate lets this run in
        with fanout_tenant_write(row.makerspace_id, operation=operation, counts=counts) as go:
            if not go:
                continue
            closed.discard(row.makerspace_id)
            tried += 1
            try:
                counts[operation] = counts.get(operation, 0) + int(bool(work(row)))
            except Exception:
                counts["skipped"] = counts.get("skipped", 0) + 1
                logger.exception("machine_job_sweep_failed", extra={"operation": operation, "job_id": row.pk})


def _remind_quote(row):
    from apps.machines.notifications_job_flow import notify_job
    with transaction.atomic():
        claimed = Job.objects.filter(pk=row.pk, status=Job.Status.QUOTED, quote_reminded_at__isnull=True,
                                     quote_approved_at__isnull=True).update(quote_reminded_at=timezone.now())
        if claimed:
            row.refresh_from_db()
            notify_job(row, "quote_reminder")
        return claimed


def _remind_pickup(row, stage):
    from apps.machines.notifications_job_flow import notify_job
    with transaction.atomic():
        claimed = Job.objects.filter(pk=row.pk, status=Job.Status.COMPLETED,
                                     pickup_reminders_sent__lt=stage).update(pickup_reminders_sent=stage)
        if claimed:
            row.refresh_from_db()
            notify_job(row, "pickup_reminder")
        return claimed


def run_job_flow_sweep(*, now=None):
    from apps.audit.models import AuditLog
    from apps.machines.job_charges import SUBJECT
    from apps.machines.service_workflow_review import decline_quote, promote_prepaid
    from apps.makerspaces.scheduled_scope import live_space_ids
    from apps.payments.models import Payment
    now = now or timezone.now()
    counts = {"skipped": 0}
    quoted = Job.objects.filter(status=Job.Status.QUOTED, quote_approved_at__isnull=True)
    _each(_rows(quoted.filter(quote_expires_at__lte=now), "quote_expired"), "quote_expired", counts,
          lambda row: decline_quote(row, None, expired=True, now=now))
    due = now - timedelta(days=job_policy.QUOTE_REMINDER_DAY)
    _each(_rows(quoted.filter(quote_reminded_at__isnull=True, quoted_at__lte=due, quote_expires_at__gt=now),
                "quote_reminder"), "quote_reminder", counts, _remind_quote)
    awaiting = Job.objects.filter(status=Job.Status.QUOTED, prepay=True, quote_approved_at__isnull=False)
    payments = Payment.objects.filter(makerspace_id=OuterRef("makerspace_id"), subject_type=SUBJECT,
                                      subject_id=OuterRef("pk"))
    settled = payments.filter(status__in=PAID_OR_WAIVED_PAYMENT_STATUSES)
    charges_off = ~Q(makerspace_id__in=live_space_ids(("charges.enabled", "charges.machines")))
    ready = awaiting.filter(Exists(settled) | (~Exists(payments) & charges_off))
    _each(_rows(ready, "prepaid_queued"), "prepaid_queued", counts, promote_prepaid)
    expired = awaiting.filter(quote_expires_at__lte=now).filter(Exists(payments.filter(status=Payment.Status.PENDING)))
    failures = AuditLog.objects.filter(
        makerspace_id=OuterRef("makerspace_id"), target_type=Job._meta.label_lower,
        target_id=Cast(OuterRef("pk"), CharField()), action="machine_service.quote_checkout_close_failed",
    ).order_by("-created_at").values("created_at")[:1]
    expired = expired.alias(last_close_failure=Subquery(failures))
    # Full-profile ticks try untouched quotes first and rotate persistent failures.
    # Free-profile chunks already page past failures with their durable PK cursor.
    _each(_rows(expired, "prepaid_expired", F("last_close_failure").asc(nulls_first=True)), "prepaid_expired", counts,
          lambda row: decline_quote(row, None, expired=True, now=now))
    for stage, days in enumerate(job_policy.PICKUP_REMINDER_DAYS, start=1):
        ready = Job.objects.filter(status=Job.Status.COMPLETED, pickup_reminders_sent__lt=stage,
                                   completed_at__lte=now - timedelta(days=days))
        # Only the latest step that is due is sent; the earlier ones count as passed (decision 2398).
        for later in job_policy.PICKUP_REMINDER_DAYS[stage:stage + 1]:
            ready = ready.filter(completed_at__gt=now - timedelta(days=later))
        _each(_rows(ready, f"pickup_reminder_{stage}"), f"pickup_reminder_{stage}", counts,
              lambda row, s=stage: _remind_pickup(row, s))
    return counts
