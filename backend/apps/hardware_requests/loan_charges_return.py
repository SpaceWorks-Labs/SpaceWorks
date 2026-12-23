"""Loan close: rental charged at return, the late fee (computed once), and release of an
uncollected deposit.

Split out of `loan_payments.py` (still the public barrel). The entry point swallows
payment failures, because a provider outage must never undo a physical return. The late
fee stays per loan, at the highest late rate among the loan's items (A2), computed once
through the pricing kernel and never recomputed.
"""

from django.db import transaction
from django.utils import timezone

from apps.core.lock_order import lock_makerspace, lock_makerspaces
from apps.audit import services as audit
from apps.hardware_requests import notifications
from apps.hardware_requests.loan_charges_common import (
    CLOSED_STATUSES,
    _existing,
    _get_or_create,
    _schedule_checkout,
    fee_exempt,
    loans_enabled,
)
from apps.hardware_requests.loan_charges_issue import charge_stage
from apps.hardware_requests.models import HardwareRequest
from apps.payments.models import Payment, RefundCase
from apps.payments.reconciliation import cancel_pending
from apps.payments.constants import PAID_PAYMENT_STATUSES


def on_request_closed(request_id, actor, now=None):
    """Post-commit: rental (at return), the late fee, then release an uncollected deposit."""
    request = HardwareRequest.objects.select_related("makerspace").filter(pk=request_id).first()
    if request is None or request.status not in CLOSED_STATUSES:
        return None
    # A retry uses the recorded return time so delays cannot add late days.
    closed_at = now or request.closed_at or timezone.now()
    _rental_at_return(request, actor, closed_at)
    fee = None
    with charge_stage(request, actor, "return", Payment.SubjectType.LOAN_LATE_FEE):
        fee = raise_late_fee(request, actor, closed_at)
    void_uncollected_deposit(request, actor, stage="return")
    return fee


def void_uncollected_deposit(request, actor, *, stage):
    """Void an unpaid deposit or record what is owed back when pickup closes."""
    # Run independently of fee pricing and of the current charge-tracking switch.
    with charge_stage(request, actor, stage, Payment.SubjectType.LOAN_DEPOSIT):
        if stage == "pickup_close":
            lock_makerspaces((request.makerspace_id,), role="write", serialize=True)
        payment = cancel_pending(makerspace=request.makerspace, subject_type=Payment.SubjectType.LOAN_DEPOSIT,
                                 subject_id=request.pk, actor=actor, pending_only=stage != "pickup_close")
        if stage == "pickup_close" and payment is not None:
            from apps.audit.models import AuditLog
            from apps.payments.services_refund_cases import open_due_case

            if payment.status not in PAID_PAYMENT_STATUSES:
                return
            facts = {"request_id": request.pk, "stage": stage, "subject_type": Payment.SubjectType.LOAN_DEPOSIT,
                     "deposit_release_assessed": True}
            if AuditLog.objects.filter(makerspace_id=request.makerspace_id, target_type=request._meta.label_lower,
                                       target_id=str(request.pk), action="loan.charge_checked", meta__contains=facts).exists():
                return
            open_due_case(payment, reason_code=RefundCase.ReasonCode.LOAN_NOT_COLLECTED,
                          actor=actor, cancelled_at=request.closed_at)
            audit.record(actor, "loan.charge_checked", makerspace=request.makerspace, target=request, meta=facts)


def _rental_at_return(request, actor, closed_at):
    from apps.audit.models import AuditLog
    from apps.hardware_requests.loan_charges_rental import DEFERRED, raise_rental

    if not loans_enabled(request.makerspace) or fee_exempt(request):
        return None
    issue_log = AuditLog.objects.filter(makerspace_id=request.makerspace_id, target_type=request._meta.label_lower,
                                       target_id=str(request.pk))
    checked = issue_log.filter(action="loan.charge_checked", meta__stage="issue", meta__subject_type="loan_rental")
    if not checked.exists() and not issue_log.filter(action=DEFERRED).exists():
        # The loan can close before a missed issue hook was recovered. Re-enter its
        # checkout pricing seam first, which will also record any return-time deferral.
        with charge_stage(request, actor, "issue", Payment.SubjectType.LOAN_RENTAL):
            raise_rental(request, actor, at="checkout")
        if not checked.exists():
            return None
    with charge_stage(request, actor, "return", Payment.SubjectType.LOAN_RENTAL):
        return raise_rental(request, actor, at="return", now=closed_at)
    return None


@transaction.atomic
def raise_late_fee(request, actor, now):
    # Unlike new voluntary obligations, return fees survive an in-flight departure.
    # Serialize the check and debt with Stage A, and keep its extra audit atomic.
    from apps.accounts.models import User
    from apps.payments.pricing import quote
    from apps.payments.pricing.charging import record_free
    from apps.tenant_migration.gate_runtime import assert_write_allowed
    assert_write_allowed(request.makerspace_id)
    lock_makerspace(request.makerspace_id, role="write")
    owner = User.objects.select_for_update(no_key=True).filter(pk=request.requester_id).first()
    if request.return_due_at is None or not loans_enabled(request.makerspace) or fee_exempt(request):
        return None
    existing = _existing(request, Payment.SubjectType.LOAN_LATE_FEE)
    if existing is not None:
        # Computed once at close, never recomputed: a fee that grew after the fact
        # would be a charge the member never saw raised.
        return existing
    from apps.hardware_requests.renewal_late_days import overdue_renewal_periods
    priced = quote(request.makerspace, "loans", request, member=request.requester,
                   params={"components": ("late",), "now": now, "overdue_periods": overdue_renewal_periods(request)})
    if priced.total <= 0:
        if priced.lines:
            record_free(priced, actor=actor, makerspace=request.makerspace, target=request,
                        subject_type=Payment.SubjectType.LOAN_LATE_FEE, subject_id=request.pk)
        return None
    payment, created = _get_or_create(
        request, Payment.SubjectType.LOAN_LATE_FEE, priced, actor, f"Late return fee - request #{request.pk}",
    )
    if created:
        audit.record(
            actor, "loan.late_fee_raised", makerspace=request.makerspace, target=request,
            meta={"request_id": request.pk, "payment_id": payment.pk, "amount": str(payment.amount),
                  "currency": payment.currency, "days_late": priced.lines[0].detail["days_late"]},
        )
        if owner is not None and owner.deletion_requested_at is not None:
            audit.record(
                actor, "account.obligation_after_deletion", makerspace=request.makerspace,
                target=owner, meta={"request_id": request.pk, "payment_id": payment.pk,
                                    "subject_type": Payment.SubjectType.LOAN_LATE_FEE},
            )
        notifications.notify_loan_charge(request, "late_fee_raised", payment)
    if payment.status == Payment.Status.PENDING:
        _schedule_checkout(payment)
    return payment
