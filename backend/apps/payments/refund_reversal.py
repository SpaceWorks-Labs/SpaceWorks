"""A provider reports that a refund it had confirmed did not reach the payer (decision 2198).

The settled row is never edited. A FAILED row amends it, which takes it out of every
total (so the balance reopens), its credit note is offset, and staff get the case back.
"""

from django.utils import timezone

from apps.audit import services as audit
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


def _return_to_staff(payment, failed, cases, *, actor):
    """Put the retry-or-decline work back in the queue, opening a case when there was none."""
    from apps.payments.refund_policy import area_for
    from apps.payments.services_refund_cases import mark_approval_failed, record_case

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
