"""Moving a booking: its included plan hours and its price, re-taken for the NEW time.

Runs inside the move's locked transaction, after the new window passed admission (decision
226(d) for the hours, decision 2186 for the price). The live hours row (member term or
organization bank) is released first, so the old and the new window are both priced from the
same balance with the same rules; a booking that holds no hours is priced without any.

Nothing changes unless the move itself changes the quote: a different total, or more included
hours (or another term / period) than the booking held. Then `price_confirmation` must match
the digest `staff_price_confirmation` issues, else 409 `price_changed` with the fresh preview
and the whole transaction rolls back. `booking_move_money` then settles the debt: a settled
charge or one with a live rail is never edited, so a member gets 409 without a preview. Staff
may move it: an unpaid charge behind a mere checkout link is replaced once the provider confirms
the link is closed (decision 2222), anything else keeps its old price and staff are told.
"""
from django.utils.translation import gettext

from apps.payments.availability import charge_tracking_enabled
from apps.payments.pricing.errors import PriceChanged

from . import booking_move_money, included_hours, included_hours_ledger, organization_hours
from .staff_price_confirmation import confirmed_quote, verify


def _held(space, locked, organization):
    """Lock the pool this booking draws from; `(minutes, term or period)` it holds, or None."""
    makerspace = space.makerspace
    if organization is not None:  # B13: the organization's pool, not the member's plan
        if organization_hours.lock_bank(makerspace, organization) is None:
            return None
        live = organization_hours.live_consumption(locked)
        return None if live is None else (-live.minutes, live.period_key)
    if not included_hours_ledger.applies(makerspace):
        return None
    included_hours.lock_term(makerspace, locked.member, space, locked.starts_at)
    live = included_hours_ledger.live_consumption(locked)
    return None if live is None else (live.minutes, live.term_id)


def retake_hours_for_move(space, locked, *, actor, old_window, staff=False, price_confirmation=None):
    """Returns the audit facts of a price change, `{}` when the move changes no money."""
    if locked.member_id is None or not charge_tracking_enabled(space.makerspace, "bookings"):
        return {}
    organization = organization_hours.organization_of(locked)
    held = _held(space, locked, organization)
    if held is not None:
        included_hours_ledger.release(locked, actor)
    basis = {"exempt": held is None, "organization": organization if held is not None else None}
    _, before = confirmed_quote(space, locked.member, *old_window, **basis)
    _, after = confirmed_quote(space, locked.member, locked.starts_at, locked.ends_at, **basis)
    more_hours = False
    if held is not None:
        info = after.included_hours or {}
        source = info.get("period_key" if organization is not None else "term_id")
        more_hours = source != held[1] or int(info.get("applied_minutes") or 0) > held[0]
    money = {}
    if more_hours or (before.total, before.currency) != (after.total, after.currency):
        state = booking_move_money.current_charge(locked)
        moves_money = after.total != state.total
        if moves_money and state.closed and not staff:
            raise PriceChanged(gettext(
                "The new time changes the price, and this booking is already paid or a payment is "
                "under way. Ask the staff to move it for you."))
        verify(space, locked.member, locked.starts_at, locked.ends_at, price_confirmation or "", **basis)
        if held is not None:
            included_hours_ledger.consume(locked, actor=actor)
        if moves_money:
            money = booking_move_money.apply(locked, actor, state, after, staff=staff)
    elif held is not None:
        included_hours_ledger.consume(locked, actor=actor)
    return money
