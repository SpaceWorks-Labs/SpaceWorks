"""Staff decisions on a refund case. Approval is the ONLY place a case becomes money.

Approve, under Payment -> RefundCase locks:
* online charge -> a PENDING `Refund` through `open_refund_locked`; the provider call
  runs after commit through the existing send/settle path. A refused refund moves the
  case to APPROVAL_FAILED so staff can retry or decline (R2).
* offline charge -> `record_offline_refund`, which demands a receipt (method,
  reference, date) because the money is handed back in person (R3).
Deciding needs subject authority for the charge's domain; recording cash also needs
RECORD_PAYMENT. A price-difference case (lane L24: a price lowered after payment, or a
prepaid job cheaper than its quote) is decided by the Space Manager or a finance admin
instead (`price_drop.approval`), and approving one never ends a membership term. With
the payments rail removed an online case can only be declined (R4).
"""

from django.utils.translation import gettext
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied

from apps.core.lock_order import lock_makerspace, lock_makerspaces
from apps.payments.exceptions_refunds import RefundCaseConflict, RefundNotAllowed
from apps.payments.models import Payment, RefundCase
from apps.payments.price_drop.approval import is_difference_case, require_decider
from apps.payments.reconciliation_authority import may_record_cash
from apps.payments.money import quantize_money
from apps.payments.refund_case_access import visible_cases
from apps.payments.refund_places import name_places, places_for
from apps.payments.refund_policy import case_capture, has_local_capture_rail, precision_ok, refundable_balance
from apps.payments.services_refund_cases import _lock_payment, _notify, record_case


def _lock_case(case, actor):
    lock_makerspaces((case.payment.makerspace_id,), role="write", serialize=True)
    payment = _lock_payment(case.payment_id, makerspace_id=case.payment.makerspace_id)
    locked = RefundCase.objects.select_for_update(of=("self",)).get(pk=case.pk)
    locked.payment = payment
    if not visible_cases(actor, payment.makerspace_id).filter(pk=locked.pk).exists():
        raise NotFound(gettext("Refund case not found."))
    require_decider(actor, payment, locked)
    if locked.status not in RefundCase.ACTIVE_STATUSES:
        raise RefundCaseConflict(gettext("This refund case is already closed."), "refund_case_closed", status=locked.status)
    return payment, locked


def _amount(raw, case, payment, balance):
    if raw in (None, ""):
        raw = min(case.due_amount, balance)
    try:
        amount = Decimal(str(raw))
        valid = amount.is_finite() and amount > 0 and precision_ok(amount, payment.currency)
    except (InvalidOperation, TypeError, ValueError):
        raise RefundNotAllowed(gettext("Refund amount is invalid."), "refund_amount_invalid")
    if not valid:
        raise RefundNotAllowed(gettext("Refund amount is invalid for this currency."), "refund_amount_invalid")
    if amount > balance:
        raise RefundCaseConflict(gettext("Refund exceeds the refundable balance."), "refund_exceeds_balance",
                                 balance=str(balance))
    return quantize_money(amount, payment.currency)


def approve_case(case, *, actor, amount=None, reason="", note="", receipt=None, keep_membership=False,
                 cancel_tickets=False, seat_ids=None):
    if cancel_tickets:
        from apps.payments.refund_ticket_cancel import require_cancel_tickets_allowed
        require_cancel_tickets_allowed(case)
    exhausted = False
    term_to_end = None
    with transaction.atomic():
        # Cash approval can issue a numbered credit note under this same lock.
        lock_makerspace(case.payment.makerspace_id, role="write")
        payment, locked = _lock_case(case, actor)
        if locked.area == RefundCase.Area.MEMBERSHIP and keep_membership is None:
            raise RefundNotAllowed(gettext("Choose whether to keep the membership when approving these refunds."),
                                   "keep_membership_required")
        capture = case_capture(locked)
        if locked.separate_capture and (capture is None or capture.captured_amount is None or not has_local_capture_rail(payment)):
            raise RefundCaseConflict(gettext("This capture cannot be refunded from this charge."),
                                     "refund_capture_unavailable")
        balance = refundable_balance(payment, capture=capture)
        if balance <= 0:
            # Refunded outside the case already: nothing left to approve (R7).
            locked.status, locked.decided_at = RefundCase.Status.VOID, timezone.now()
            locked.save(update_fields=["status", "decided_at", "updated_at"])
            record_case(actor, "payment.refund_case_voided", locked, reason="balance_exhausted")
            exhausted = True
        else:
            refund = _approve_locked(payment, locked, actor=actor, amount=_amount(amount, locked, payment, balance),
                                     reason=reason or "Refund approved", note=note, receipt=receipt, capture=capture,
                                     seat_ids=seat_ids, cancel_tickets=cancel_tickets)
            if not keep_membership and not locked.separate_capture and not is_difference_case(locked):
                from apps.payments.refund_membership_term import queue_term_end
                term_to_end = queue_term_end(locked, payment, actor)
    if exhausted:
        raise RefundCaseConflict(gettext("Nothing is left to refund on this charge."), "refund_exceeds_balance",
                                 balance="0.00")
    if refund.status == refund.Status.PENDING:
        _send_after_commit(refund, actor)
    if term_to_end is not None:
        from apps.payments.refund_membership_term import end_term_after_commit
        end_term_after_commit(locked, actor, term_id=term_to_end)
    if cancel_tickets:
        from apps.payments.refund_ticket_cancel import cancel_tickets_after_commit
        cancel_tickets_after_commit(locked, payment, actor)
    return RefundCase.objects.select_related("payment__makerspace", "refund").get(pk=locked.pk)


def _approve_locked(payment, case, *, actor, amount, reason, note, receipt, capture, seat_ids=None, cancel_tickets=False):
    online = capture is not None or payment.status == Payment.Status.PAID_ONLINE
    if online:
        from apps.separability.tombstones import app_is_tombstoned
        if app_is_tombstoned("payments_rail"):
            raise RefundCaseConflict(gettext("Online refunds are not available on this deployment; decline instead."),
                                     "refund_rail_unavailable")
    elif not may_record_cash(actor, payment):
        raise PermissionDenied(gettext("Recording a cash refund requires record_payment."))
    elif not receipt:
        raise RefundNotAllowed(gettext("An offline refund needs a receipt: method, reference and date."),
                               "refund_receipt_required")
    places = places_for(payment, amount, seat_ids=seat_ids, case=case, cancel_tickets=cancel_tickets)
    # Mark the decision BEFORE the refund exists: the refund path voids every still-active
    # case once the balance reaches zero, and this one is not still active.
    case.status, case.approved_amount, case.decision_note = RefundCase.Status.APPROVED, amount, (note or "")[:500]
    case.decided_by, case.decided_at = actor, timezone.now()
    case.save(update_fields=["status", "approved_amount", "decision_note", "decided_by", "decided_at", "updated_at"])
    if online:
        from apps.payments.services_refunds import open_refund_locked
        refund = open_refund_locked(payment, amount=amount, reason=reason, actor=actor, capture=capture)
    else:
        from apps.payments.services_refunds_offline import record_offline_refund
        refund = record_offline_refund(payment, amount=amount, reason=reason, receipt=receipt, actor=actor,
                                       case=case)
    name_places(refund, places, actor=actor)
    case.refund = refund
    case.save(update_fields=["refund", "updated_at"])
    record_case(actor, "payment.refund_case_approved", case, refund_id=refund.pk, amount=str(amount))
    if refund.status == refund.Status.SUCCEEDED:
        # An offline refund is already paid out; an online one is announced once the provider accepts it
        # (`settle_refund`), never before: a refusal must not leave the payer holding an "approved" notice.
        _notify(case, "refund_request_approved")
    return refund


def _send_after_commit(refund, actor):
    """Provider I/O outside every lock. A refusal is settled FAILED, which moves the case
    to APPROVAL_FAILED inside `settle_refund` -- the same place a failing webhook lands."""
    def send():
        from apps.payments.services_refunds import dispatch_refund
        dispatch_refund(refund, actor=actor)

    transaction.on_commit(send, robust=True)


@transaction.atomic
def decline_case(case, *, actor, note):
    payment, locked = _lock_case(case, actor)
    locked.status, locked.decision_note = RefundCase.Status.DECLINED, (note or "")[:500]
    locked.decided_by, locked.decided_at = actor, timezone.now()
    locked.save(update_fields=["status", "decision_note", "decided_by", "decided_at", "updated_at"])
    record_case(actor, "payment.refund_case_declined", locked)
    _notify(locked, "refund_request_declined")
    return locked
