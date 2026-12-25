"""The front desk (`SELL_SHOP`): a sale paid and handed over at once, and desk payment for an
online "pay at the desk" order.

Payment at the desk is cash, UPI (L5's UPI QR for the exact amount) or a card on an external
terminal (#76: no terminal integration). Each is recorded as an offline `ManualSettlement`
(method, reference, received date) in the SAME transaction as the sale, through the
ledger's `apply_reconciliation`, which also issues the L5 receipt. The two-person check
(`billing.maker_checker`) applies to the cash-up, not to each sale (Q-S19), so a desk sale
never waits for a checker. With `shop.cash_up` on, a cash sale needs an open cash session
and belongs to it.
"""

import hashlib
import json

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext

from apps.core.lock_order import lock_related_makerspaces
from apps.audit import services as audit
from apps.makerspaces.platform import feature_enabled

from .errors import ShopRefused, out_of_stock
from .gates import require_selling, write_allowed
from .models import ShopCashSession, ShopOrder

DESK_METHODS = ("cash", "upi", "card_machine")


def open_session(space):
    """The drawer taking cash. One closed and waiting for its second check is not it."""
    return ShopCashSession.objects.select_for_update().filter(
        makerspace=space, status=ShopCashSession.Status.OPEN).first()


def _session_for(space, method, currency):
    if method != "cash" or not feature_enabled(space, "shop.cash_up"):
        return None
    session = open_session(space)
    if session is None:
        raise ShopRefused("cash_session_closed", gettext("Open the cash drawer (a cash session) before taking cash."))
    if session.currency != currency:
        raise ShopRefused("cash_session_currency_mismatch", gettext("The open cash drawer uses a different currency."))
    return session


def _settle(payment, actor, settlement):
    """Lock the charge and record the desk receipt with it (no maker-checker: Q-S19)."""
    from apps.payments.models import Payment
    from apps.payments.reconciliation import apply_reconciliation

    locked = Payment.objects.select_for_update(of=("self",)).select_related("makerspace").get(pk=payment.pk)
    if locked.status != Payment.Status.PENDING:
        raise ShopRefused("order_not_payable", gettext("This charge is already settled."))
    return apply_reconciliation(locked, actor, Payment.Status.PAID_OFFLINE, settlement)


def _receipt(method, reference, received_at):
    from apps.payments.serializers_reconciliation import ManualSettlementSerializer

    receipt = ManualSettlementSerializer(data={
        "method": method, "reference": (reference or "")[:64], "received_at": received_at or timezone.now(),
    })
    receipt.is_valid(raise_exception=True)
    return receipt.validated_data


def _paid_and_collected(order, actor):
    now = timezone.now()
    order.status, order.paid_at, order.collected_at, order.collected_by = (
        ShopOrder.Status.COLLECTED, now, now, actor)
    order.save(update_fields=["status", "paid_at", "collected_at", "collected_by"])


def pos_sale(space, *, actor, lines, member=None, method="cash", reference="", received_at=None, digest=None,
             receipt_email="", idempotency_key=""):
    """Sell at the desk, then send the receipt if an address was typed (after the sale is committed).

    The returned order carries ``receipt_delivery`` when a receipt was asked for."""
    order = _record_sale(space, actor=actor, lines=lines, member=member, method=method, reference=reference,
        received_at=received_at, digest=digest, receipt_email=receipt_email, idempotency_key=idempotency_key)
    if receipt_email and feature_enabled(order.makerspace, "shop.receipts"):
        from .receipt_mail import receipt_for_sale

        # A member's address is used once, not stored.
        order.receipt_delivery = receipt_for_sale(order, receipt_email, actor)
    return order


def _record_sale(space, *, actor, lines, member=None, method="cash", reference="", received_at=None, digest=None,
                 receipt_email="", idempotency_key=""):
    """A desk sale: priced, sold from stock now, paid offline and handed over. Returns the order."""
    from apps.inventory.availability import InsufficientStock, sell_shop_stock
    from apps.makerspaces.guards import require_module_locked
    from apps.audit.command_retry import repeated
    from apps.payments.pricing import verify_digest

    from .checkout import _prior_order
    from .orders_core import create_order, raise_charge
    from .pricing import _merged, priced_basket

    if method not in DESK_METHODS:
        raise ShopRefused("order_not_payable", gettext("Choose cash, UPI or card."))
    key = (idempotency_key or "").strip()[:64]
    fingerprint = ""
    with transaction.atomic():
        space = require_module_locked(space, "shop")
        write_allowed(space)
        if key:
            intent = [sorted(_merged(lines).items()), getattr(member, "pk", None), method, reference,
                      received_at.isoformat() if received_at else None, digest or None, receipt_email]
            fingerprint = hashlib.sha256(json.dumps(intent).encode()).hexdigest()
            prior = _prior_order(space, None, key, None, pos_actor=actor, pos_fingerprint=fingerprint)
            if prior is not None:
                return repeated(prior[0], prior[0].created_at)
        require_selling(space)
        basket = priced_basket(space, lines, person=member, public=False, lock=True)
        verify_digest(basket.quote, digest or None)
        session = _session_for(space, method, basket.quote.currency)
        order = create_order(space, basket, channel=ShopOrder.Channel.POS, status=ShopOrder.Status.AWAITING_PAYMENT,
                             actor=actor, buyer=basket.member, guest_email=receipt_email if not basket.member else "",
                             idempotency_key=key, request_fingerprint=fingerprint)
        payment = raise_charge(order, basket, actor=actor)
        order = ShopOrder.objects.select_for_update().get(pk=order.pk)
        try:
            sell_shop_stock(order, basket.stock_pairs(), actor=actor, reason=f"Desk sale #{order.pk}")
        except InsufficientStock as exc:
            raise out_of_stock(exc, basket.labels) from None
        from .consumable_costs import record_sale_costs
        record_sale_costs(order, actor=actor)
        _paid_and_collected(order, actor)
        if payment is not None:
            _settle(payment, actor, _receipt(method, reference, received_at))
        if session is not None:
            ShopOrder.objects.filter(pk=order.pk).update(cash_session=session)
        audit.record(actor, "shop.pos_sale", makerspace=space, target=order, meta={
            "order_id": order.pk, "total": str(order.amount_due), "currency": order.currency, "method": method if payment else "free",
            "member": basket.member is not None, "cash_session_id": getattr(session, "pk", None)})
    order.refresh_from_db()
    return order


def collect_payment(order, *, actor, method="cash", reference="", received_at=None, hand_over=True):
    """Take payment at the desk for an online pay-at-desk order, then (usually) hand it over."""
    from apps.payments.models import Payment

    from .settlement import settle_locked

    if method not in DESK_METHODS:
        raise ShopRefused("order_not_payable", gettext("Choose cash, UPI or card."))
    with transaction.atomic():
        order = lock_related_makerspaces(
            ShopOrder.objects.select_related('makerspace')
            .filter(pk=order.pk), role="write",
        ).select_for_update(of=('self',)).get()
        write_allowed(order.makerspace)
        if order.status not in ShopOrder.OPEN_STATUSES:
            raise ShopRefused("order_not_payable", gettext("This order is not waiting for payment."), status=order.status)
        from .pickup_status import pickup_requires_staff_confirmation
        if hand_over and pickup_requires_staff_confirmation(order):  # decision 221(h), as collect() refuses
            raise ShopRefused("pickup_interrupted", gettext("This order's event pickup was interrupted. Move the pickup to "
                                                    "the space before handing it over."))
        payment = Payment.objects.select_for_update().filter(
            makerspace_id=order.makerspace_id, subject_type=Payment.SubjectType.SHOP_ORDER, subject_id=order.pk,
        ).first()
        if payment is None:
            raise ShopRefused("order_not_payable", gettext("This order has nothing to pay."))
        if payment.status != Payment.Status.PENDING:
            raise ShopRefused("order_not_payable", gettext("This charge is already settled."))
        session = _session_for(order.makerspace, method, payment.currency)
        settle_locked(order, actor=actor, collect=hand_over, reject_shortage=True)
        _settle(payment, actor, _receipt(method, reference, received_at))
        if session is not None:
            ShopOrder.objects.filter(pk=order.pk).update(cash_session=session)
        audit.record(actor, "shop.order_paid_at_desk", makerspace=order.makerspace, target=order, meta={
            "order_id": order.pk, "method": method, "handed_over": order.status == ShopOrder.Status.COLLECTED,
            "total": str(payment.amount), "currency": payment.currency,
            "cash_session_id": getattr(session, "pk", None)})
    order.refresh_from_db()
    if hand_over and order.status == ShopOrder.Status.COLLECTED:
        # m10 / decision 221(h): a desk hand-over tells the buyer and signed destinations exactly as `collect()`.
        from .notices import buyer_notice
        from .webhooks import handover_event, order_webhook
        buyer_notice(order, "shop_order_collected")
        order_webhook(order, handover_event(order))
    return order
