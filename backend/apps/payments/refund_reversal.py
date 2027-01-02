"""A provider reports that a refund it had confirmed did not reach the payer (decision 2198).

The settled row is never edited. A FAILED row amends it, which takes it out of every
total (so the balance reopens), its credit note is offset, and staff get the case back.
"""

from decimal import Decimal

from django.utils import timezone

from apps.audit import services as audit
from apps.audit.models import AuditLog
from apps.payments.models import Payment, Refund, RefundCase


#: The entry `events.programme_charges.close_charge` leaves on a charge it closed.
PROGRAMME_CLOSED = {"submission_fee": "event.submission.fee_closed", "team_registration": "event.team.payment_closed",
                    "event_deposit": "event.deposit.closed"}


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


def return_direct_refund(refund, cases, *, actor):
    """A refund staff sent outside every case did not go through. While it was on its way its money counted
    as gone, so a cancellation in that time was offered too little or nothing: staff decide about it now.

    Caller holds the Payment lock. A refusal in the same request is shown to whoever pressed the button and
    needs no case, unless the booking or the place ended in between."""
    from apps.payments.services_refund_cases import _active, _notify

    if reopen_voided_cases(refund, actor=actor) or cases or refund.capture_payment_key:
        return
    payment = refund.payment
    answered_at_once = not refund.external_refund_id and refund.not_found_at is None
    if answered_at_once and not _ended_since(payment, refund.created_at):
        return
    active = _active(payment)
    if active is None:
        _open_failed_case(payment, refund, actor=actor)
        return
    _add_failed_amount(payment, active, refund, actor)
    _notify(active, "refund_due_opened")


def _ended_since(payment, when):
    """What the charge paid for ended after `when`: a booking, a place of an order, or an entry fee, team charge
    or deposit that was closed. The sweep finds registrations and terms itself."""
    from apps.separability.tombstones import app_is_tombstoned

    if payment.subject_type == Payment.SubjectType.BOOKING and not app_is_tombstoned("bookings"):
        from apps.bookings.models import Booking
        return Booking.objects.filter(pk=payment.subject_id, cancelled_at__gte=when).exists()
    if payment.subject_type == Payment.SubjectType.EVENT_ORDER and not app_is_tombstoned("events"):
        from apps.events.models import EventOrderSeat
        return EventOrderSeat.objects.filter(order_id=payment.subject_id, voided_at__gte=when).exists()
    if payment.subject_type in PROGRAMME_CLOSED:
        return AuditLog.objects.filter(
            makerspace_id=payment.makerspace_id, action=PROGRAMME_CLOSED[payment.subject_type],
            target_type="payments.payment", target_id=str(payment.pk), created_at__gte=when).exists()
    return False


def paid_after_all(refund, *, actor):
    """The provider made a refund that was given up: what the waiting case owed for it is paid."""
    from apps.payments.refund_case_money import shares_of
    from apps.payments.services_refund_cases import _active, record_case

    case = _active(refund.payment)
    shares = shares_of(case) if case is not None else []
    kept = [share for share in shares if not (
        share.get("reason_code") == RefundCase.ReasonCode.PROVIDER_REFUND_FAILED and share.get("refund_id") == refund.pk)]
    if len(kept) == len(shares):
        return
    gone = sum(Decimal(share["share"]) for share in shares if share not in kept)
    case.due_amount = max(case.due_amount - gone, Decimal("0"))
    case.policy_snapshot = {**case.policy_snapshot, "shares": kept}
    case.save(update_fields=["due_amount", "policy_snapshot", "updated_at"])
    case.payment = refund.payment
    record_case(actor, "payment.refund_case_updated", case, due_amount=str(case.due_amount),
                reason_code=RefundCase.ReasonCode.PROVIDER_REFUND_FAILED)


def _return_to_staff(payment, failed, cases, *, actor):
    """Put the retry-or-decline work back in the queue, opening a case when there was none."""
    from apps.payments.services_refund_cases import mark_approval_failed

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
        _open_failed_case(payment, failed, actor=actor)
        return
    for case in targets:
        case.payment = payment
        case.refund = failed
        case.save(update_fields=["refund", "updated_at"])
    mark_approval_failed(targets, failed, actor=actor)


def _open_failed_case(payment, failed, *, actor):
    from apps.payments.refund_policy import area_for
    from apps.payments.services_refund_cases import mark_approval_failed, record_case

    case = RefundCase.objects.create(
        payment=payment, kind=RefundCase.Kind.REQUEST, area=area_for(payment), refund=failed,
        reason_code=RefundCase.ReasonCode.PROVIDER_REFUND_FAILED, due_amount=failed.amount,
        approved_amount=failed.amount, status=RefundCase.Status.APPROVAL_FAILED,
    )
    record_case(actor, "payment.refund_case_opened", case, due_amount=str(failed.amount),
                reason_code=case.reason_code)
    mark_approval_failed([case], failed, actor=actor)


def _add_failed_amount(payment, case, failed, actor):
    """The joined case was opened for something else, so it must owe the failed amount as well."""
    from apps.payments.refund_policy import refundable_balance, round_down
    from apps.payments.services_refund_cases import record_case

    total = round_down(min(case.due_amount + failed.amount, refundable_balance(payment)), payment.currency)
    facts = {"rule": "provider_refund_failed", "share": str(failed.amount), "refund_id": failed.amends_id or failed.pk,
             "reason_code": RefundCase.ReasonCode.PROVIDER_REFUND_FAILED}
    shares = list((case.policy_snapshot or {}).get("shares", []))
    case.due_amount = total
    case.policy_snapshot = {**(case.policy_snapshot or {}), "shares": [*shares, facts]}
    case.save(update_fields=["due_amount", "policy_snapshot", "updated_at"])
    case.payment = payment
    record_case(actor, "payment.refund_case_updated", case, due_amount=str(total),
                reason_code=RefundCase.ReasonCode.PROVIDER_REFUND_FAILED)
