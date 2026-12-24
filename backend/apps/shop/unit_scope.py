"""Unit limits in the shop (decision 2304).

Reading an order, collecting it and taking its payment follow the shop role (decision 963). Prices and tax
rates belong to the whole space, so staff limited to one unit leave them as they are. They cancel, refund and mail
the receipts of their own unit's buyers only; an order without an account belongs to no unit, except for the cashier
who has just made that sale.
"""
from datetime import timedelta

from django.utils import timezone

from apps.accounts import rbac
from apps.makerspaces.member_unit_scope import allowed_user_ids, require_space_wide, require_user_in_scope

from .gates import MANAGE, SELL

#: How long a counter sale counts as just made for the cashier who made it.
JUST_SOLD = timedelta(minutes=30)


def require_price_change(actor, space_id, before, after):
    """Refuse a new price or tax rate to staff limited to one unit; sending the saved value back is no change."""
    if before != after:
        require_space_wide(actor, space_id, MANAGE)


def own_fresh_sale(actor, order):
    """The cashier's own counter sale without an account, just made: they may still mail its receipt or undo it."""
    return (order.channel == order.Channel.POS and order.buyer_id is None and order.created_by_id == actor.pk
            and timezone.now() - order.created_at <= JUST_SOLD)


def require_order_in_unit(actor, order, action):
    """404 when the buyer is not of the unit the actor's `action` is limited to."""
    if not own_fresh_sale(actor, order):
        require_user_in_scope(actor, order.makerspace_id, order.buyer_id, action)


def buyer_outside_unit(actor, order, cache):
    """Whether the money and receipt buttons are closed to this actor. `cache` keeps one answer per space."""
    if order.makerspace_id not in cache:
        action = MANAGE if rbac.can(actor, MANAGE, order.makerspace_id) else SELL
        cache[order.makerspace_id] = allowed_user_ids(actor, order.makerspace_id, action)
    allowed = cache[order.makerspace_id]
    return allowed is not None and order.buyer_id not in allowed and not own_fresh_sale(actor, order)
