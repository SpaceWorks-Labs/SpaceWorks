"""Opening, upgrading and closing refund cases. No function here moves money.

Lock order everywhere: domain row (held by the caller) -> Payment -> RefundCase ->
Refund, matching `settle_refund` (Payment -> Refund). Every writer locks the Payment
first, so the one-active-case and one-due-case rules are decided under that lock and
a booking cancellation can never hit an IntegrityError on them (R1).
"""

from decimal import Decimal

from django.utils.translation import gettext
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.core.lock_order import lock_makerspaces
from apps.audit import services as audit
from apps.audit.models import AuditLog
from apps.payments.exceptions_refunds import RefundCaseConflict, RefundNotAllowed
from apps.payments.models import Payment, RefundCase
from apps.payments.refund_case_dues import case_dues
from apps.payments.refund_case_money import about, cancellation_assessed, offers
from apps.payments.refund_policy import area_for, assess, refundable_balance, round_down
from apps.payments.constants import PAID_PAYMENT_STATUSES


def _lock_payment(payment_id, *, makerspace_id=None):
    rows = Payment.objects.select_for_update(of=("self",)).select_related("makerspace")
    if makerspace_id is not None:
        rows = rows.filter(makerspace_id=makerspace_id)
    return rows.get(pk=payment_id)


def _active(locked):
    return RefundCase.objects.select_for_update().filter(
        payment=locked, status__in=RefundCase.ACTIVE_STATUSES, separate_capture=False,
    ).first()


def record_case(actor, action, case, **meta):
    audit.record(actor, action, makerspace=case.payment.makerspace, target=case.payment,
                 meta={"case_id": case.pk, "payment_id": case.payment_id, "kind": case.kind,
                       "status": case.status, **meta})


def _notify(case, event, reason_code=None):
    from apps.payments.notifications_refund_cases import notify_member_case_opened, notify_refund_case
    notify_refund_case(case, event)
    if event == "refund_due_opened":
        # F9: a cancellation that opens (or grows) a case also tells the payer; reason-filtered there.
        notify_member_case_opened(case, reason_code)


@transaction.atomic
def open_due_case(payment, *, reason_code, actor, cancelled_at=None, ended_by=None):
    """Record what a cancellation of a SETTLED charge entitles the member to (R5).

    Nothing opens when the policy owes nothing. An existing active case -- typically a
    member's own request -- is upgraded in place instead of a second one opening (R1).
    A cancellation is assessed at most once per payment; a price drop is no assessment.
    """
    lock_makerspaces((payment.makerspace_id,), role="write", serialize=True)
    locked = _lock_payment(payment.pk, makerspace_id=payment.makerspace_id)
    if locked.status not in PAID_PAYMENT_STATUSES:
        return None
    if reason_code == RefundCase.ReasonCode.LOAN_NOT_COLLECTED:
        from apps.hardware_requests.models import HardwareRequest

        if locked.subject_type != Payment.SubjectType.LOAN_DEPOSIT or not HardwareRequest.objects.filter(
            pk=locked.subject_id, makerspace_id=locked.makerspace_id,
            status__in=(HardwareRequest.Status.CANCELLED, HardwareRequest.Status.EXPIRED),
        ).exists():
            return None
    elif locked.subject_type == Payment.SubjectType.LOAN_DEPOSIT:
        return None
    if cancellation_assessed(locked):
        return None
    due, snapshot = assess(locked, reason_code=reason_code, cancelled_at=cancelled_at, ended_by=ended_by)
    if due <= 0:
        return None
    case = _active(locked)
    if (case is not None and offers(case)) or RefundCase.objects.filter(
            payment=locked, kind=RefundCase.Kind.DUE, separate_capture=False).exists():
        # A price drop or a failed refund came first: its money stays owed and the cancellation joins it.
        from apps.payments.services_refund_partial import add_due_share
        return add_due_share(locked, amount=due, reason_code=reason_code, actor=actor, snapshot=snapshot, take_over=True)
    if case is not None:
        case.kind, case.reason_code, case.due_amount, case.policy_snapshot = (
            RefundCase.Kind.DUE, reason_code, due, snapshot)
        case.save(update_fields=["kind", "reason_code", "due_amount", "policy_snapshot", "updated_at"])
        record_case(actor, "payment.refund_case_updated", case, due_amount=str(due), reason_code=reason_code)
    else:
        case = RefundCase.objects.create(
            payment=locked, kind=RefundCase.Kind.DUE, area=area_for(locked), reason_code=reason_code,
            due_amount=due, policy_snapshot=snapshot,
        )
        record_case(actor, "payment.refund_case_opened", case, due_amount=str(due), reason_code=reason_code)
    _notify(case, "refund_due_opened")
    return case


@transaction.atomic
def request_refund(payment, *, member, reason):
    """A member asks for money back on their own settled charge; staff decide."""
    lock_makerspaces((payment.makerspace_id,), role="write", serialize=True)
    locked = _lock_payment(payment.pk, makerspace_id=payment.makerspace_id)
    if locked.member_id != member.pk:
        raise RefundNotAllowed(gettext("Only the payer can ask for a refund."), "refund_request_not_allowed")
    if locked.status not in PAID_PAYMENT_STATUSES:
        raise RefundNotAllowed(gettext("Only a paid charge can be refunded."), "refund_not_settled")
    if locked.subject_type == Payment.SubjectType.LOAN_DEPOSIT:
        # A deposit has its own release path once the loan closes (R8).
        raise RefundNotAllowed(gettext("Deposits are released by staff when the loan closes."), "refund_request_not_allowed")
    if refundable_balance(locked) <= 0:
        raise RefundNotAllowed(gettext("This charge has already been refunded in full."), "refund_exceeds_balance")
    reason = (reason or "").strip()[:500]
    case = _active(locked)
    if case is not None:
        if case.kind == RefundCase.Kind.DUE and case.requested_by_id is None:
            # The space already owes something here; the member's words join that case.
            case.member_reason, case.requested_by = reason, member
            case.save(update_fields=["member_reason", "requested_by", "updated_at"])
            record_case(member, "payment.refund_case_updated", case, requested=True)
            _notify(case, "refund_request_received")
            return case
        raise RefundCaseConflict(gettext("A refund request is already open for this charge."), "refund_request_exists",
                                 case_id=case.pk)
    case = RefundCase.objects.create(
        payment=locked, kind=RefundCase.Kind.REQUEST, area=area_for(locked),
        reason_code=RefundCase.ReasonCode.MEMBER_REQUEST, member_reason=reason, requested_by=member,
    )
    record_case(member, "payment.refund_case_opened", case, reason_code=case.reason_code)
    _notify(case, "refund_request_received")
    return case


def withdrawable(case):
    """Only a plain request. Shares are money the space owes, such as a price drop that joined it."""
    return case.kind == RefundCase.Kind.REQUEST and case.status == RefundCase.Status.OPEN and not offers(case)


@transaction.atomic
def withdraw_request(case, *, member):
    """The member takes back their own request. What the space owes is not theirs (R1)."""
    lock_makerspaces((case.payment.makerspace_id,), role="write")
    payment = _lock_payment(case.payment_id, makerspace_id=case.payment.makerspace_id)
    locked = RefundCase.objects.select_for_update(of=("self",)).get(pk=case.pk, payment=payment)
    locked.payment = payment
    if locked.requested_by_id != member.pk:
        raise RefundCaseConflict(gettext("Only the member who asked can withdraw."), "refund_case_not_withdrawable")
    if not withdrawable(locked):
        raise RefundCaseConflict(gettext("This refund can no longer be withdrawn."), "refund_case_not_withdrawable")
    locked.status, locked.decided_at = RefundCase.Status.WITHDRAWN, timezone.now()
    locked.save(update_fields=["status", "decided_at", "updated_at"])
    record_case(member, "payment.refund_case_withdrawn", locked)
    return locked


def approved_cases_for_refund(refund_id):
    """Lock the approved case(s) whose latest attempt is `refund_id`. Caller holds the Payment lock."""
    return list(RefundCase.objects.select_related("payment__makerspace").select_for_update(of=("self",))
        .filter(refund_id=refund_id, status=RefundCase.Status.APPROVED))


def release_rows(refund):
    """`[(meta, when)]`: every time a case went back to staff because `refund` did not go through."""
    payment = refund.payment
    return list(AuditLog.objects.filter(
        makerspace_id=payment.makerspace_id, target_type="payments.payment", target_id=str(payment.pk),
        action="payment.refund_case_approval_failed", meta__refund_id=refund.pk,
    ).order_by("created_at", "pk").values_list("meta", "created_at"))


def released_cases_for_refund(refund):
    """Lock the case(s) still waiting for staff that `refund` was released from, also when a later
    failed refund has joined them since."""
    released = {}
    for meta, when in release_rows(refund):
        released.setdefault(meta.get("case_id"), (meta, when))
    cases = list(RefundCase.objects.select_related("payment__makerspace").select_for_update(of=("self",))
        .filter(Q(refund_id=refund.pk) | Q(pk__in=[pk for pk in released if pk]), payment_id=refund.payment_id,
                status=RefundCase.Status.APPROVAL_FAILED))
    for case in cases:
        case.released = released.get(case.pk)
    return cases


def _added_since_release(case, refund):
    meta = getattr(case, "released", None) and case.released[0]
    if not meta or meta.get("due_amount") is None:
        return Decimal("0")
    before = Decimal(meta["due_amount"])
    if meta.get("kind") == RefundCase.Kind.REQUEST and case.kind == RefundCase.Kind.DUE:
        before = max(before, refund.amount)  # a cancellation replaced the amount rather than adding to it
    return max(case.due_amount - before, Decimal("0"))


def approve_released_cases(cases, refund, *, actor):
    """The provider made that refund after all: the case is paid for that amount, and whatever was
    added while it waited stays open as a case of its own."""
    for case in cases:
        added, later_refund = _added_since_release(case, refund), getattr(case, "refund_id", None)
        case.status, case.refund = RefundCase.Status.APPROVED, refund
        fields, rest = ["status", "refund", "updated_at"], None
        if added:
            snapshot = dict(case.policy_snapshot or {})
            count = case.released[0].get("shares", 0)
            shares = list(snapshot.get("shares", []))
            owed = round_down(min(added, refundable_balance(case.payment)), case.payment.currency)
            if owed > 0:
                later = [due.pk for due in case_dues(case) if due.created_at > case.released[1]]
                snapshot["moved_due_ids"] = [*snapshot.get("moved_due_ids", []), *later]
                rest = (owed, {"shares": shares[count:], "due_ids": later})
            case.due_amount -= added
            case.policy_snapshot = {**snapshot, "shares": shares[:count]}
            fields += ["due_amount", "policy_snapshot"]
        case.save(update_fields=fields)
        record_case(actor, "payment.refund_case_approved", case, refund_id=refund.pk)
        if rest:
            _open_rest(case, *rest, later_refund if later_refund != refund.pk else None, actor=actor)
    return cases


def _open_rest(closed, owed, snapshot, later_refund, *, actor):
    """The part of a released case the late refund did not pay."""
    shares = snapshot["shares"]
    has_due = RefundCase.objects.filter(payment=closed.payment, kind=RefundCase.Kind.DUE,
                                        separate_capture=False).exists()
    case = RefundCase.objects.create(
        payment=closed.payment, kind=RefundCase.Kind.REQUEST if has_due else RefundCase.Kind.DUE,
        area=closed.area, reason_code=(shares[-1].get("reason_code") if shares else None) or closed.reason_code,
        due_amount=owed, refund_id=later_refund, policy_snapshot=snapshot)
    record_case(actor, "payment.refund_case_opened", case, due_amount=str(owed), reason_code=case.reason_code)
    _notify(case, "refund_due_opened")


def mark_approval_failed(cases, refund, *, actor):
    for case in cases:
        case.status = RefundCase.Status.APPROVAL_FAILED
        case.save(update_fields=["status", "updated_at"])
        # What the case owed now: a late success of this refund pays this much of it and no more.
        record_case(actor, "payment.refund_case_approval_failed", case, refund_id=refund.pk,
                    due_amount=str(case.due_amount),
                    shares=len((case.policy_snapshot or {}).get("shares", [])))
        _notify(case, "refund_approval_failed")


def notify_approved(cases):
    """The provider accepted the refund for these locked cases: tell each payer once (decision 623)."""
    for case in cases:
        _notify(case, "refund_request_approved")


def void_exhausted_cases(locked, *, actor, reason="balance_exhausted", refund=None):
    """Close active cases once nothing is left to refund on the charge (R7).

    Called by every path that adds a counted refund, inside its Payment lock -- a staff
    refund raised outside the case must not leave a case promising money that is gone.
    `refund`: the refund that took the rest; when it fails the case comes back (`refund_reversal.reopen_voided_cases`).
    """
    if refundable_balance(locked) > 0:
        return []
    lock_makerspaces((locked.makerspace_id,), role="write")
    closed = []
    for case in RefundCase.objects.select_for_update().filter(
        payment=locked, status__in=RefundCase.ACTIVE_STATUSES, separate_capture=False,
    ):
        case.status, case.decided_at = RefundCase.Status.VOID, timezone.now()
        case.save(update_fields=["status", "decided_at", "updated_at"])
        record_case(actor, "payment.refund_case_voided", case, reason=reason,
                    **({"refund_id": refund.pk} if refund is not None else {}))
        closed.append(case)
    return closed


@transaction.atomic
def void_reversed_due_case(payment, *, reason_code, actor, reason):
    """Close the OPEN case a now-reversed cause opened or joined (a reinstated project). Returns the case, or None.

    A member's own request that the cause joined closes with it; the member can ask again. Other money in
    the case, such as a price drop, stays owed.
    Only a case still awaiting staff is voided; one already approved (or failed after approval) is staff's
    to decline, so the caller refuses the reversal instead of overriding a decision.
    """
    lock_makerspaces((payment.makerspace_id,), role="write")
    locked = _lock_payment(payment.pk, makerspace_id=payment.makerspace_id)
    case = RefundCase.objects.select_for_update().filter(
        about(reason_code), payment=locked, status=RefundCase.Status.OPEN).first()
    if case is None:
        return None
    from apps.payments.refund_case_reversal import take_off
    if take_off(case, reason_code) > 0:
        case.save(update_fields=["reason_code", "due_amount", "policy_snapshot", "updated_at"])
        record_case(actor, "payment.refund_case_updated", case, due_amount=str(case.due_amount), reason=reason)
        return case
    case.status, case.decided_at = RefundCase.Status.VOID, timezone.now()
    case.save(update_fields=["status", "decided_at", "updated_at"])
    record_case(actor, "payment.refund_case_voided", case, reason=reason)
    return case
