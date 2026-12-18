"""Restart the online checkout of a guest's unpaid order, from its signed status link.

A guest who closes the hosted checkout has no account to come back through; the status
token is the only handle they hold. The order must still be payable (held or awaiting
payment, not expired) and the online rail must be on. The existing rail then reuses a
live checkout page or mints a fresh one; nothing is repriced and no stock moves.
"""

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext

from apps.audit import services as audit
from apps.core.lock_order import lock_makerspaces

from .errors import ShopRefused
from .gates import online_rail, require_feature, write_allowed
from .models import ShopOrder
from .orders_core import order_payment

PAYABLE = (ShopOrder.Status.HELD, ShopOrder.Status.AWAITING_PAYMENT)


def restart_checkout(space, order):
    """The hosted checkout URL for `order`'s pending charge; typed refusals otherwise."""
    from .checkout import checkout_url

    write_allowed(space)
    require_feature(space, "shop.online")
    expired = order.expires_at is not None and order.expires_at <= timezone.now()
    if order.status not in PAYABLE or expired:
        raise ShopRefused("order_not_payable", gettext("This order can no longer be paid online."))
    payment = order_payment(order)
    if payment is None or payment.status != "pending" or not online_rail(space):
        raise ShopRefused("order_not_payable", gettext("This order can't be paid online."))
    url = checkout_url(payment, propagate_gate_refusal=True)
    if not url:
        raise ShopRefused("checkout_unavailable", gettext("Online payment is unavailable right now. Try again shortly."))
    with transaction.atomic():
        lock_makerspaces((space.pk,), role="write")
        audit.record(None, "shop.checkout_restarted", makerspace=space, target=order,
                     meta={"order_id": order.pk, "payment_id": payment.pk, "guest": order.buyer_id is None})
    return url
