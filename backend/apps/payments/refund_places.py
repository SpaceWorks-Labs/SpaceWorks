"""The ledger's side of "which place of a ticket order is this refund for" (`events.orders_refund_places`).

Only a ticket order has places, so a deployment without the events app never asks.
"""

from django.utils.translation import gettext

from apps.payments.models import Payment


def _asks(payment):
    from apps.separability.tombstones import app_is_tombstoned
    return payment.subject_type == Payment.SubjectType.EVENT_ORDER and not app_is_tombstoned("events")


def refuse_smaller_case(payment, amount, seat_ids=None):
    """The ledger's rule for a direct refund that names no place, on every kind of charge (B25-r9 O1): a part
    refund beside a smaller waiting case pays that money twice.

    A case for all that is left cannot: its approval only pays what the refund left. Nor can a refund of
    all that is left: it closes the case. The approval of a case is not asked, it is the waiting money.
    `seat_ids` name places only on a ticket order; on any other charge they change nothing.
    """
    if seat_ids and _asks(payment):
        return
    from apps.payments.exceptions_refunds import RefundCaseConflict
    from apps.payments.models import RefundCase
    from apps.payments.refund_policy import refundable_balance

    case = RefundCase.objects.filter(payment=payment, status__in=RefundCase.ACTIVE_STATUSES,
                                     separate_capture=False).order_by("pk").first()  # a charge has one at most
    if case is None or not case.due_amount:
        return
    balance = refundable_balance(payment)
    if case.due_amount < balance and amount < balance:
        raise RefundCaseConflict(gettext(
            "A refund of %(amount)s for this charge waits for a decision. Approve or decline that one first.")
            % {"amount": f"{case.due_amount} {payment.currency.upper()}"},
            "refund_waiting_for_place", case_id=case.pk)


def places_for(payment, amount, *, seat_ids=None, case=None, cancel_tickets=False):
    """The places to keep with the refund about to be made; raises 409 when staff must choose them."""
    if not _asks(payment):
        return []
    from apps.events.orders_refund_places import places_for as decide
    return decide(payment, amount, seat_ids=seat_ids, case=case, cancel_tickets=cancel_tickets)


def name_places(refund, parts, *, actor):
    if parts:
        from apps.events.orders_refund_places import name_places as keep
        keep(refund, parts, actor=actor)


def same_places(payment, refund, seat_ids):
    if seat_ids is None or not _asks(payment):
        return True
    from apps.events.orders_refund_places import same_places as same
    return same(payment, refund, seat_ids)


def name_from_case(refund, case, release, *, actor):
    if _asks(refund.payment):
        from apps.events.orders_refund_places import name_from_case as keep
        keep(refund, case, release, actor=actor)
