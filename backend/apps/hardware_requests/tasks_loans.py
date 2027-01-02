"""Loan reservation sweep (lane L12): pickup expiry, waitlist offer lapses and pickup-expiring reminders."""

from datetime import timedelta

from celery import shared_task
from django.db.models import CharField, Exists, OuterRef, Q
from django.db.models.functions import Cast
from django.utils import timezone
from apps.payments.constants import PAID_PAYMENT_STATUSES


@shared_task(name="apps.hardware_requests.tasks_loans.sweep_loan_pickups_task")
def sweep_loan_pickups_task():
    from apps.hardware_requests.pickup_reminders import remind_expiring_pickups
    from apps.hardware_requests.request_lifecycle import expire_due_requests
    expired = expire_due_requests()
    # Decision 221(f): remind borrowers whose accepted request is about to lapse (after the expiry pass,
    # so a request that just expired is never reminded).
    remind_expiring_pickups()
    return expired


def sweep_missing_loan_charges(*, now=None, limit=100, makerspace_id=None):
    from apps.accounts import rbac
    from apps.audit.models import AuditLog
    from apps.hardware_requests.loan_charges_common import CLOSED_STATUSES
    from apps.hardware_requests.loan_charges_issue import on_request_issued
    from apps.hardware_requests.loan_charges_return import on_request_closed, void_uncollected_deposit
    from apps.hardware_requests.models import HardwareRequest
    from apps.makerspaces.scheduled_scope import live_space_ids
    from apps.operations.cloud_jobs import bounded, rotation
    from apps.operations.sweep_isolation import keep_going
    from apps.payments.models import Payment
    from apps.tenant_migration.gate_runtime import fanout_tenant_write
    from apps.tenant_migration.space_history import only_from_here

    now = now or timezone.now()
    status = HardwareRequest.Status
    scoped = rbac.scope_for_scheduled_work(HardwareRequest.objects.all(), makerspace_id=makerspace_id)
    rows = scoped.filter(
        makerspace_id__in=live_space_ids(("charges.enabled", "charges.loans")), requester__is_walk_in=False,
    )
    cutoff = now - timedelta(days=7)
    stages = (
        ("issue", only_from_here(rows.filter(
            status__in=[status.ISSUED, status.PARTIALLY_RETURNED], issued_at__gte=cutoff), "issued_at"),
         on_request_issued, (Payment.SubjectType.LOAN_DEPOSIT, Payment.SubjectType.LOAN_RENTAL)),
        ("return", only_from_here(rows.filter(status__in=CLOSED_STATUSES, closed_at__gte=cutoff), "closed_at"),
         on_request_closed,
         (Payment.SubjectType.LOAN_DEPOSIT, Payment.SubjectType.LOAN_RENTAL, Payment.SubjectType.LOAN_LATE_FEE)),
        ("pickup_close", only_from_here(scoped.filter(status__in=(status.CANCELLED, status.EXPIRED)), "closed_at"), None,
         (Payment.SubjectType.LOAN_DEPOSIT,)),
    )
    counts = {"processed": 0, "skipped": 0}
    for stage, candidates, run, subjects in stages:
        ready = None
        for subject in subjects:
            payment = Payment.objects.filter(makerspace_id=OuterRef("makerspace_id"),
                                             subject_type=subject, subject_id=OuterRef("pk"))
            logs = AuditLog.objects.filter(
                makerspace_id=OuterRef("makerspace_id"), target_type="hardware_requests.hardwarerequest",
                target_id=Cast(OuterRef("pk"), CharField()), meta__contains={"stage": stage, "subject_type": subject},
            )
            completed = Exists(logs.filter(action="loan.charge_checked"))
            backoff = Exists(logs.filter(action="loan.charge_failed", created_at__gte=now - timedelta(minutes=15)))
            missing = ~completed & ~backoff
            if stage in ("return", "pickup_close") and subject == Payment.SubjectType.LOAN_DEPOSIT:
                unsettled = Q(Exists(payment.filter(status=Payment.Status.PENDING)))
                if stage == "pickup_close":
                    assessed = Exists(logs.filter(action="loan.charge_checked", meta__deposit_release_assessed=True))
                    unsettled |= Q(Exists(payment.filter(status__in=PAID_PAYMENT_STATUSES))) & ~assessed
                missing = ~backoff & unsettled
            else:
                missing &= ~Exists(payment)
            ready = missing if ready is None else ready | missing
        label = f"loan-missing-{stage}:{makerspace_id}"
        # In turn: the loans of a read-only or frozen space stay due and must not fill every run.
        for row in bounded.page(rotation.turn(candidates.filter(ready), label, limit), label):
            with (keep_going("loans.missing_charges", request_id=row.pk, stage=stage),
                  fanout_tenant_write(row.makerspace_id, operation="loan_charge_recovery", counts=counts) as allowed):
                if allowed:
                    if stage == "pickup_close":
                        void_uncollected_deposit(row, None, stage=stage)
                    else:
                        run(row.pk, None)
                    counts["processed"] += 1
    return counts
