"""The ledger's side of "which place of a ticket order is this refund for" (`events.orders_refund_places`).

Only a ticket order has places, so a deployment without the events app never asks.
"""

from apps.payments.models import Payment


def _asks(payment):
    from apps.separability.tombstones import app_is_tombstoned
    return payment.subject_type == Payment.SubjectType.EVENT_ORDER and not app_is_tombstoned("events")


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
