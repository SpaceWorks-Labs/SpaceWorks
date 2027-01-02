"""Decision 2232: what a re-run costs, and why.

A paid job is never charged twice for one result: a re-run of a FAILED prepaid job is covered
while the original's charge is paid and has not been refunded or offered back, unless staff
recorded that the member caused the failure. No recorded cause counts as covered.
"""

from django.db.models import Q
from django.utils.translation import gettext

from apps.audit.services import record
from apps.payments.constants import PAID_PAYMENT_STATUSES
from apps.payments.models import Payment, RefundCase
from apps.payments.refund_policy import refund_principal, unrefunded_balance

from .models import MachineServiceRequest
from .service_errors import ServiceInvalidTransition

#: A new price for the same job, not the job's money coming back.
ADJUSTMENTS = (RefundCase.ReasonCode.PRICE_DROP, RefundCase.ReasonCode.QUOTE_DIFFERENCE)
S = MachineServiceRequest.Status
DELIVERED = (S.COMPLETED, S.COLLECTED, S.UNCOLLECTED)


def _offered(case):
    """True when `case` offers the job's money back (merged shares keep their own reason)."""
    reasons = {case.reason_code, *(share.get("reason_code") for share in
                                   (case.policy_snapshot or {}).get("shares", []))}
    if case.status in RefundCase.ACTIVE_STATUSES:
        reasons.discard(RefundCase.ReasonCode.MEMBER_REQUEST)  # asked for, not offered
    return bool(reasons - set(ADJUSTMENTS))


def money_still_held(payment):
    """The charge still stands: nothing was given or offered back beyond agreed price adjustments."""
    if payment is None or payment.status in (Payment.Status.PENDING, Payment.Status.WAIVED):
        return True
    if payment.status not in PAID_PAYMENT_STATUSES:
        return False
    payment = Payment.objects.get(pk=payment.pk)  # fresh capture flags
    cases = list(RefundCase.objects.filter(payment=payment, separate_capture=False, status__in=(
        *RefundCase.ACTIVE_STATUSES, RefundCase.Status.APPROVED)))
    if any(_offered(case) for case in cases):
        return False
    agreed = sum(case.due_amount or 0 for case in cases if case.status == RefundCase.Status.APPROVED
                 and case.reason_code in ADJUSTMENTS)
    balance = unrefunded_balance(payment)
    return balance > 0 and refund_principal(payment) - balance <= agreed


def ran_free(job):
    """Staff declared this job (or the one it re-runs) free after its refund (decision 2277)."""
    from apps.audit.models import AuditLog

    return AuditLog.objects.filter(
        makerspace_id=job.makerspace_id, action="machine_service.run_free",
        target_type=MachineServiceRequest._meta.label_lower, target_id=str(job.reprint_of_id or job.pk),
    ).exists()


def covers_rerun(original):
    """Whether a re-run of `original` is paid by the original's charge."""
    from .job_charges import prepaid_payment

    if original.status != S.FAILED or original.fail_fault == "member" or not original.prepay:
        return False
    root_id = original.reprint_of_id or original.pk
    chain = MachineServiceRequest.objects.filter(
        Q(pk=root_id) | Q(reprint_of_id=root_id), makerspace_id=original.makerspace_id)
    # A delivered result, or a later failure the member caused (its difference is owed back), ends the cover.
    if chain.filter(Q(status__in=DELIVERED, reprint_of_id=root_id) | Q(fail_fault="member")).exists():
        return False
    return ran_free(original) or money_still_held(prepaid_payment(original))


def approved_quote(original):
    """A re-run after a failure that was not the member's keeps the price they approved."""
    if original.status != S.FAILED or original.fail_fault == "member":
        return {}
    return {name: getattr(original, name)
            for name in ("quote_snapshot", "quote_digest", "quoted_at", "quote_approved_at")}


def record_late_fault(original, actor, fault):
    """Staff name the cause of a failure that had none, when they reprint it."""
    if not fault or original.status != S.FAILED or original.fail_fault == fault:
        return
    if original.fail_fault:
        raise ServiceInvalidTransition(gettext("A cause is already recorded for this failure."))
    original.fail_fault = fault
    original.save(update_fields=["fail_fault", "updated_at"])
    record(actor, "machine_service.fault_recorded", makerspace=original.makerspace, target=original,
           meta={"fault": fault})
    if fault == "member":
        # The money step a member-fault failure takes: the failure charge, and anything above it back.
        from .service_workflow_failure import after_fail
        after_fail(original, actor)
