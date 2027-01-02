"""What the refund cases of one charge say about its price and about earlier cancellations.

A price drop and a cancellation can both open the one `due` case of a charge. They are not the same: a
price drop only lowers what the thing cost, so a later cancellation still owes the policy's share of the
rest (decision 2377). Whoever asks "was a cancellation of this charge already assessed" asks here, never
the case's kind alone.
"""

from decimal import Decimal

from django.db.models import Exists, OuterRef, Q

from apps.payments.models_refund_cases import RefundCase

ZERO = Decimal("0")


def shares_of(case):
    return list((case.policy_snapshot or {}).get("shares", []))


def _lowers(share):
    from apps.payments.price_drop import SOURCES

    return share.get("source") in SOURCES


def offers(case):
    """The space already offers money in this case. A member's plain request offers nothing yet."""
    return bool(shares_of(case)) or case.reason_code == RefundCase.ReasonCode.PROVIDER_REFUND_FAILED


def _cancels(share):
    """Lowering the price is no cancellation, and neither is a refund that did not reach the payer."""
    return not _lowers(share) and share.get("reason_code") != RefundCase.ReasonCode.PROVIDER_REFUND_FAILED


def lowered(payment, offered_of):
    """The part of the cases that lowered the price: paid out, on its way or waiting. What staff declined
    or cut lowered nothing, and neither did a void case. `offered_of(shares)` picks the lowering part."""
    total = ZERO
    for case in payment.refund_cases.all():
        standing = (*RefundCase.ACTIVE_STATUSES, RefundCase.Status.APPROVED)
        if case.status not in standing or getattr(case, "separate_capture", False):
            continue
        offered = offered_of(shares_of(case))
        if case.status == RefundCase.Status.APPROVED and case.approved_amount is not None:
            offered -= min(max(case.due_amount - case.approved_amount, ZERO), offered)
        total += offered
    return total


def price_lowered(payment):
    """`lowered` for a charge that paid for one thing: every price drop on it counts."""
    return lowered(payment, lambda shares: sum(
        (Decimal(str(share.get("share") or 0)) for share in shares if _lowers(share)), ZERO))


def waiting_shares(payment):
    """Money already offered in the case that waits for staff."""
    return sum((case.due_amount for case in payment.refund_cases.all()
                if case.status in RefundCase.ACTIVE_STATUSES and not case.separate_capture and offers(case)), ZERO)


def free_to_give(payment):
    """What the charge still holds that no waiting case has claimed."""
    from apps.payments.refund_policy import refundable_balance

    waiting = sum((case.due_amount or ZERO for case in payment.refund_cases.all()
                   if case.status in RefundCase.ACTIVE_STATUSES and not case.separate_capture), ZERO)
    return max(refundable_balance(payment) - waiting, ZERO)


def cancellation_assessed(payment):
    """A cancellation was already put before staff on this charge, whatever they decided. A void case was
    never decided: its cancellation was reversed, or nothing was left to give back."""
    for case in payment.refund_cases.all():
        if case.separate_capture or case.status == RefundCase.Status.VOID:
            continue
        shares = shares_of(case)
        if any(_cancels(share) for share in shares):
            return True
        if case.kind == RefundCase.Kind.DUE and (not shares or "rule" in case.policy_snapshot):
            return True
    return False


def about(reason_code):
    """For a `RefundCase` query: ordinary cases opened for `reason_code`, or that it joined later."""
    return Q(separate_capture=False) & (
        Q(reason_code=reason_code) | Q(policy_snapshot__shares__contains=[{"reason_code": reason_code}]))


def has_due_case():
    """For a `Payment` query: an ordinary due case. One for a separate capture is about other money."""
    return Exists(RefundCase.objects.filter(payment=OuterRef("pk"), kind=RefundCase.Kind.DUE, separate_capture=False))
