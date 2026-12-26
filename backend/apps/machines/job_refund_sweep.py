"""The second attempt at the refund case of a prepaid job that was stopped.

Cancelling or rejecting a job never waits for its money (`job_refunds`), so an error there is only logged.
The job's audit entry says who stopped it and from which state. `payments.refund_case_sweeper` runs what is
found here once per space and hour; a job whose charge already has its case is left alone.
"""

from django.db import transaction
from django.db.models import Q

from apps.audit.models import AuditLog
from apps.core.lock_order import lock_makerspaces
from apps.payments.constants import PAID_PAYMENT_STATUSES
from apps.payments.models import Payment, RefundCase

from .models import MachineServiceRequest

STOPPED = ("machine_service.cancelled", "machine_service.rejected")


def _assessed(payment):
    from apps.payments.refund_case_money import about

    reasons = RefundCase.ReasonCode
    return RefundCase.objects.filter(
        about(reasons.STAFF_CANCELLED) | about(reasons.JOB_CANCELLED), payment=payment,
    ).exclude(status=RefundCase.Status.VOID).exists()


def _paid_for_a_later_job(job):
    """Whether a later re-run on the same charge is still open or was finished: the money pays for that one.
    A re-run without `prepay` is charged by itself, so it says nothing about this charge."""
    Status = MachineServiceRequest.Status
    root = job.reprint_of_id or job.pk
    return MachineServiceRequest.objects.filter(
        Q(pk=root) | Q(reprint_of_id=root), makerspace_id=job.makerspace_id, pk__gt=job.pk, prepay=True,
    ).exclude(status__in=(Status.CANCELLED, Status.REJECTED, Status.FAILED)).exists()


def job_steps(space, *, since):
    """`(subject, work)` for every stopped prepaid job whose charge is still open, or paid and never assessed."""
    from .job_charges import prepaid_payment

    stopped = {meta.get("request_id"): meta for meta in AuditLog.objects.filter(
        makerspace=space, action__in=STOPPED, created_at__gte=since).order_by("created_at", "pk").values_list("meta", flat=True)}
    Status = MachineServiceRequest.Status
    for job in MachineServiceRequest.objects.filter(
            makerspace=space, pk__in=list(stopped), prepay=True, status__in=(Status.CANCELLED, Status.REJECTED),
    ).select_related("makerspace", "reprint_of").order_by("pk"):
        payment, meta = prepaid_payment(job), stopped[job.pk]
        if payment is None:
            continue
        ran = meta.get("previous_status") == Status.IN_PROGRESS
        if payment.status not in PAID_PAYMENT_STATUSES and (ran or payment.status != Payment.Status.PENDING):
            continue
        if payment.status in PAID_PAYMENT_STATUSES and _assessed(payment):
            continue
        if _paid_for_a_later_job(job):
            continue
        yield (payment.subject_type, payment.subject_id), lambda job=job, pk=payment.pk, meta=meta: _repeat(
            job, pk, by_owner=meta.get("cancelled_by") == "owner")


@transaction.atomic
def _repeat(job, payment_id, *, by_owner):
    from apps.payments.services_refund_cases import _lock_payment

    from .job_refunds import refund_stopped_job

    # The strength `open_due_case` needs: a lock is never raised within one transaction.
    lock_makerspaces((job.makerspace_id,), role="write", serialize=True)
    if _assessed(_lock_payment(payment_id, makerspace_id=job.makerspace_id)) or _paid_for_a_later_job(job):
        return None  # a person or another run was faster, or a re-run was made since
    return refund_stopped_job(job, None, by_owner=by_owner)
