"""Online orders (`shop.online`): quote -> hold -> one Payment -> the rail or "pay at the desk".

Inside the space lock the basket is re-quoted, checked against the digest the buyer saw
(409 `price_changed`) and frozen on the order. With `shop.holds` on its stock is held for
the online window (Q-S4: 15 minutes) or, for a pay-at-desk order, for 48 hours; with it
off the stock is only checked here and taken when payment lands. Positive priced orders
raise a charge with `charges.shop` on; with charges off new sales are refused.
The online card/UPI rail is put on top only with `payments.shop` and
credentials. A free basket is paid at once. Pickup only (Q-S3): at the space, or at one
of its events with `shop.event_pickup` on.
"""

from django.utils.translation import gettext
import logging
import hashlib
import json
from dataclasses import dataclass
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.audit import services as audit
from apps.makerspaces.platform import feature_enabled
from apps.tenant_migration.gate_errors import SourceMigrationGateError

from .errors import ShopRefused, out_of_stock
from .gates import online_rail, require_feature, require_selling, write_allowed
from .models import ShopOrder, ShopSettings

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Buyer:
    account: object
    name: str
    email: str
    actor: object
    email_code: str = ""  # a guest's proven code; spent inside the order transaction

    @property
    def is_guest(self):
        return self.account is None


def buyer_for(request, space, data, *, idempotency_key=""):
    """The signed-in person, else (with `shop.guest_checkout`) a guest with a confirmed email (#80)."""
    user = request.user
    if getattr(user, "is_authenticated", False) and getattr(user, "account_kind", None) == "member" and user.is_active:
        name = (user.get_full_name() or getattr(user, "display_name", "") or user.username).strip()
        return Buyer(account=user, name=name[:200], email=(user.email or "")[:254], actor=user)
    if not feature_enabled(space, "shop.guest_checkout"):
        raise ShopRefused("guest_identity_required", gettext("Sign in to order from this shop."))
    name, email, code = (str(data.get(key) or "").strip() for key in ("guest_name", "guest_email", "email_code"))
    if not name or not email or not code:
        raise ShopRefused("guest_identity_required", gettext("Sign in, or give your name, email and the code we emailed you."))
    from apps.hardware_requests.contact_verification import check_code, normalize_email
    from apps.makerspaces.anonymous_requesters import get_or_create_anonymous_requester

    key = (idempotency_key or "").strip()[:64]
    if not _is_retry(space, key, email, code, data):
        check_code(space, email, code)  # not spent: a refused basket leaves it usable
    return Buyer(account=None, name=name[:200], email=normalize_email(email)[:254],
                 actor=get_or_create_anonymous_requester(space), email_code=code)


def _is_retry(space, key, email, code, data):
    """A guest repeating the order that already spent this code (same key, address and basket).

    The key alone never discloses an order: the address and the spent code must match too.
    """
    from apps.hardware_requests.contact_verification import normalize_email, spent_code_matches

    prior = ShopOrder.objects.filter(makerspace=space, idempotency_key=key, buyer__isnull=True,
                                     channel=ShopOrder.Channel.ONLINE).first() if key else None
    return (prior is not None and (prior.guest_email or "").lower() == normalize_email(email)
            and prior.request_fingerprint == _request_fingerprint(data)
            and spent_code_matches(space, email, code, spent_at=prior.created_at))


def send_code(space, email):
    from apps.hardware_requests.contact_verification import issue_code

    require_feature(space, "shop.guest_checkout")
    if "@" not in str(email or ""):
        raise ShopRefused("guest_identity_required", gettext("Enter a valid email address."))
    issue_code(space, email)


def pickup_choice(space, data):
    """(pickup_at, event) -- the space, or an upcoming public event of this space."""
    if (data.get("pickup_at") or "space") != "event":
        return ShopOrder.Pickup.SPACE, None
    require_feature(space, "shop.event_pickup")
    from apps.events.website_visibility import public_events

    event = public_events(space).filter(pk=data.get("pickup_event_id"), ends_at__gt=timezone.now()).first()
    if event is None:
        raise ShopRefused("pickup_event_invalid", gettext("Choose one of this space's upcoming events."))
    return ShopOrder.Pickup.EVENT, event


def _window(space, rail):
    row = ShopSettings.for_makerspace(space)
    return timedelta(minutes=row.online_hold_minutes) if rail else timedelta(hours=row.desk_hold_hours)


def _request_fingerprint(data):
    """Canonical buyer intent, independent of prices and input line order."""
    from .pricing import _merged

    intent = {"lines": sorted(_merged(data.get("lines")).items()),
              "pickup_at": data.get("pickup_at") or ShopOrder.Pickup.SPACE,
              "pickup_event_id": data.get("pickup_event_id") if data.get("pickup_at") == "event" else None}
    return hashlib.sha256(json.dumps(intent, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _prior_order(space, buyer, key, data, *, pos_actor=None, pos_fingerprint=""):
    """Return the keyed order only for the same channel, principal and request."""
    from .orders_core import order_payment

    prior = ShopOrder.objects.filter(makerspace=space, idempotency_key=key).first()
    if prior is None:
        return None
    if pos_actor is not None:
        same = (prior.channel == ShopOrder.Channel.POS and prior.created_by_id == pos_actor.pk
                and prior.request_fingerprint == pos_fingerprint)
    elif prior.channel == ShopOrder.Channel.ONLINE:
        same_buyer = prior.buyer_id == getattr(buyer.account, "pk", None) and (
            not buyer.is_guest or (prior.guest_email or "").lower() == (buyer.email or "").lower())
        fingerprint = prior.request_fingerprint
        if not fingerprint:
            # Existing online orders predate the fingerprint; their frozen lines retain intent.
            fingerprint = _request_fingerprint({
                "lines": list(prior.lines.values("variant_id", "quantity")),
                "pickup_at": prior.pickup_at, "pickup_event_id": prior.pickup_event_id})
        same = same_buyer and fingerprint == _request_fingerprint(data)
    else:
        same = False
    if not same:
        raise ShopRefused("idempotency_key_reused", gettext("That Idempotency-Key belongs to another order."))
    return prior, order_payment(prior)


def place_online_order(space, buyer, data, *, idempotency_key=""):
    """Returns `(order, payment)`; the caller adds the hosted checkout after commit.

    A client `Idempotency-Key` makes a double submit return the FIRST order (and its charge):
    looked up before any work, and backed by a unique constraint so two simultaneous
    submits cannot both insert (the loser re-reads the winner).
    """
    from apps.groupings.eligibility import require as require_eligible  # decision 977: Who can use the shop
    require_eligible(buyer.account, space, "shop")
    key = (idempotency_key or "").strip()[:64]
    if key:
        prior = _prior_order(space, buyer, key, data)
        if prior is not None:
            return prior
    try:
        return _place_online_order(space, buyer, data, key)
    except IntegrityError as exc:
        if key and "shop_order_idempotency_once" in str(exc):
            prior = _prior_order(space, buyer, key, data)
            if prior is not None:
                return prior
        raise


def _place_online_order(space, buyer, data, key):
    from apps.inventory.availability import OutOfStock, hold_shop_checkout, shop_sellable
    from apps.makerspaces.guards import require_module_locked
    from apps.payments.pricing import verify_digest

    from .notices import buyer_notice, staff_notice
    from .orders_core import create_order, raise_charge
    from .pricing import priced_basket
    from .settlement import settle_locked

    with transaction.atomic():
        space = require_module_locked(space, "shop")
        write_allowed(space)
        require_feature(space, "shop.online")
        require_selling(space)
        if key:
            prior = _prior_order(space, buyer, key, data)
            if prior is not None:
                return prior
        spent = None
        if buyer.email_code:  # rolls back with any refusal below
            from apps.hardware_requests.contact_verification import consume_code
            spent = consume_code(space, buyer.email, buyer.email_code)
        basket = priced_basket(space, data.get("lines"), person=buyer.account, public=True, lock=True)
        verify_digest(basket.quote, data.get("quote_digest") or None)
        pickup_at, event = pickup_choice(space, data)
        rail = online_rail(space) and basket.quote.total > 0
        status = ShopOrder.Status.HELD if rail else ShopOrder.Status.AWAITING_PAYMENT
        expires_at = timezone.now() + _window(space, rail)
        order = create_order(space, basket, channel=ShopOrder.Channel.ONLINE, status=status, actor=buyer.actor,
                             buyer=buyer.account, guest_name=buyer.name if buyer.is_guest else "",
                             guest_email=buyer.email if buyer.is_guest else "", pickup_at=pickup_at,
                             pickup_event=event, expires_at=expires_at, idempotency_key=key,
                             request_fingerprint=_request_fingerprint(data))
        if spent is not None:  # ties the spent code to this order, for `_is_retry`
            spent.consumed_at = order.created_at
            spent.save(update_fields=["consumed_at"])
        pairs = basket.stock_pairs()
        try:
            if feature_enabled(space, "shop.holds"):
                hold_shop_checkout(order, pairs, expires_at=expires_at)
            else:
                for variant, _quantity in basket.items:
                    if shop_sellable(variant, bundles=basket.bundles) < _quantity:
                        raise OutOfStock(variant.pk, shop_sellable(variant, bundles=basket.bundles))
        except OutOfStock as exc:
            public_variant = next((variant for variant, _ in basket.items if variant.pk == exc.variant_id), None)
            exact = (public_variant is not None and public_variant.product.show_exact_stock
                     and feature_enabled(space, "shop.public_stock"))
            raise out_of_stock(exc, basket.labels, disclose_count=exact,
                               disclose_variant=public_variant is not None) from None
        payment = raise_charge(order, basket, actor=buyer.actor)
        audit.record(buyer.account, "shop.order_placed", makerspace=space, target=order, meta={
            "order_id": order.pk, "channel": "online", "total": str(order.amount_due), "currency": order.currency,
            "guest": buyer.is_guest,
            "rail": bool(rail), "pickup_at": pickup_at, "lines": len(basket.items)})
        if payment is None:
            settle_locked(order, actor=None)
        else:
            buyer_notice(order, "shop_order_placed")
            staff_notice(space, order, "shop_order_new")
    return order, payment


def checkout_url(payment, *, propagate_gate_refusal=False):
    """The hosted checkout for the order's charge, or "" (pay at the desk; the debt is kept)."""
    from apps.payments.services import create_checkout_url

    if payment is None or payment.status != "pending" or not online_rail(payment.makerspace):
        return ""
    try:
        return create_checkout_url(payment.pk) or ""
    except SourceMigrationGateError:
        if propagate_gate_refusal:
            raise
    except Exception:  # noqa: BLE001 - a provider failure never loses the recorded order
        pass
    logger.warning("shop_checkout_failed", extra={"payment_id": payment.pk})
    return ""
