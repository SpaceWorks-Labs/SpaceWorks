"""A provider reports that a refund it had confirmed did not reach the payer (decision 2198).

The settled row is never edited. A FAILED row amends it, which takes it out of every
total (so the balance reopens), its credit note is offset, and staff get the case back.
"""

from django.utils import timezone

from apps.audit import services as audit
from apps.audit.models import AuditLog
from apps.payments.models import Refund, RefundCase


def record_late_failure(refund, cases, *, actor):
    """Caller holds the tenant, Payment, approved-case and Refund locks. Replays are no-ops."""
    if Refund.objects.filter(amends=refund).exists():
        return None
    payment = refund.payment
    failed = Refund.objects.create(
        payment=payment, amends=refund, status=Refund.Status.FAILED, settled_at=timezone.now(),
        amount=refund.amount, currency=refund.currency, provider=refund.provider,
        capture_payment_key=refund.capture_payment_key, reason=refund.reason, created_by=refund.created_by,
    )
    audit.record(actor, "payment.refund_reversed_by_provider", makerspace=payment.makerspace, target=payment,
                 meta={"payment_id": payment.pk, "refund_id": refund.pk, "correction_id": failed.pk,
                       "amount": str(refund.amount), "currency": refund.currency})
    from apps.payments.documents import reverse_credit_note
    reverse_credit_note(payment, refund.pk, actor=actor)
    _return_to_staff(payment, failed, cases, actor=actor)
    return failed


def reopen_voided_cases(refund, *, actor):
    """The refund that closed a waiting case did not go through, so what the case owed is owed again.

    Caller holds the Payment lock. A charge has one active case at most, so nothing reopens beside one."""
    from apps.payments.refund_policy import refundable_balance
    from apps.payments.services_refund_cases import _active, record_case

    payment = refund.payment
    if refund.capture_payment_key or refundable_balance(payment) <= 0 or _active(payment) is not None:
        return []
    closed = list(AuditLog.objects.filter(
        makerspace_id=payment.makerspace_id, target_type="payments.payment", target_id=str(payment.pk),
        action="payment.refund_case_voided", meta__refund_id=refund.pk).values_list("meta__case_id", flat=True))
    case = RefundCase.objects.select_for_update().filter(
        pk__in=closed, payment=payment, status=RefundCase.Status.VOID, separate_capture=False).first()
    if case is None:
        return []
    # A case whose own approval had failed before goes back to that state.
    case.status = RefundCase.Status.APPROVAL_FAILED if case.refund_id else RefundCase.Status.OPEN
    case.decided_at, case.payment = None, payment
    case.save(update_fields=["status", "decided_at", "updated_at"])
    record_case(actor, "payment.refund_case_opened", case, due_amount=str(case.due_amount or 0),
                reason_code=case.reason_code, refund_id=refund.pk)
    from apps.payments.notifications_refund_cases import notify_refund_case
    notify_refund_case(case, "refund_due_opened")
    return [case]


def _return_to_staff(payment, failed, cases, *, actor):
    """Put the retry-or-decline work back in the queue, opening a case when there was none."""
    from apps.payments.refund_policy import area_for
    from apps.payments.services_refund_cases import mark_approval_failed, record_case

    reopen_voided_cases(failed.amends, actor=actor)  # it owes again, and the failed amount joins it below
    separate = any(case.separate_capture for case in cases)
    # One active case per charge: when another is already open, the failure joins that one.
    active = None if separate else RefundCase.objects.select_for_update(of=("self",)).filter(
        payment=payment, status__in=RefundCase.ACTIVE_STATUSES, separate_capture=False,
    ).first()
    if active is not None and active.pk not in {case.pk for case in cases}:
        _add_failed_amount(payment, active, failed, actor)
    targets = [active] if active is not None else list(cases)
    if not targets:
        case = RefundCase.objects.create(
            payment=payment, kind=RefundCase.Kind.REQUEST, area=area_for(payment),
            reason_code=RefundCase.ReasonCode.PROVIDER_REFUND_FAILED, due_amount=failed.amount,
            approved_amount=failed.amount, status=RefundCase.Status.APPROVAL_FAILED,
        )
        record_case(actor, "payment.refund_case_opened", case, due_amount=str(failed.amount),
                    reason_code=case.reason_code)
        targets = [case]
    for case in targets:
        case.payment = payment
        case.refund = failed
        case.save(update_fields=["refund", "updated_at"])
    mark_approval_failed(targets, failed, actor=actor)


def _add_failed_amount(payment, case, failed, actor):
    """The joined case was opened for something else, so it must owe the failed amount as well."""
    from apps.payments.refund_policy import refundable_balance, round_down
    from apps.payments.services_refund_cases import record_case

    total = round_down(min(case.due_amount + failed.amount, refundable_balance(payment)), payment.currency)
    facts = {"rule": "provider_refund_failed", "share": str(failed.amount), "refund_id": failed.amends_id,
             "reason_code": RefundCase.ReasonCode.PROVIDER_REFUND_FAILED}
    shares = list((case.policy_snapshot or {}).get("shares", []))
    case.due_amount = total
    case.policy_snapshot = {**(case.policy_snapshot or {}), "shares": [*shares, facts]}
    case.save(update_fields=["due_amount", "policy_snapshot", "updated_at"])
    case.payment = payment
    record_case(actor, "payment.refund_case_updated", case, due_amount=str(total),
                reason_code=RefundCase.ReasonCode.PROVIDER_REFUND_FAILED)
