"""Money a provider reports that this server cannot book is shown to a person, never only answered (decision 2464).

Two cases. A signed money event that matches no payment is answered as before and leaves one audit entry and one
notice per provider event: to the space's finance staff, or to the platform operator when no space is known. For a
space that has moved to another server the event stays refused, and the operator of this server is told once.
Only events that carry our payment or space id count: a shared provider account also reports other apps' money.
A Stripe dispute or dashboard refund carries none of its own, so its PaymentIntent is asked (``unbooked_identify``).
"""

import logging
from functools import wraps

from django.db import transaction
from django.db.models import Q
from django.utils.translation import gettext

from apps.accounts import rbac
from apps.audit import services as audit
from apps.audit.models import AuditLog
from apps.core.lock_order import lock_makerspace
from apps.payments.models import MakerspacePaymentSettings, Payment, ProcessedStripeEvent
from apps.payments.money import minor_unit_exponent
from apps.payments.provider_values import provider_value as _value
from apps.payments.unbooked_money_facts import razorpay_money, stripe_money  # noqa: F401  (callers import here)
from apps.space_controls.write_policy import ARCHIVED_SETTLEMENT, BOTH, permitted
from apps.tenant_rls.context import capability_context
from apps.tenant_migration.gate_errors import SourceMigrationGateClosed
from apps.tenant_migration.models_source_gate import SourceMigrationGate


logger = logging.getLogger(__name__)


def _digits(metadata, key):
    value = str(_value(metadata or {}, key) or "")
    return int(value) if value.isdigit() and len(value) < 19 else None


def ours(money):
    return any(_digits(money.metadata, key) is not None for key in ("payment_id", "makerspace_id"))


def _everywhere():
    """The platform-wide read path: row security would otherwise hide every other space. Only existence is asked."""
    return capability_context("notification_fanout", label="payments.unbooked_money")


def names_another_space(makerspace, money):
    """Spaces that share a provider account are each sent the other's money: the named one is told, not this one.

    The number alone proves nothing: after a move it can be another space's on this server. A connected
    account (``money.account``) belongs to one space, so nothing it sends is another's.
    """
    named = _digits(money.metadata, "makerspace_id")
    if makerspace is None or money.account or named is None or named == makerspace.pk:
        return False
    field = "razorpay_key_id" if money.provider == Payment.Provider.RAZORPAY else "stripe_publishable_key"
    with _everywhere():
        rows = MakerspacePaymentSettings.objects
        key = rows.filter(makerspace_id=makerspace.pk).values_list(field, flat=True).first()
        return bool(key) and rows.filter(makerspace_id=named, **{field: key}).exists()


def _known(money):
    """Whether some payment here already holds this money's provider ids, in whichever space."""
    with _everywhere():
        return _holds(Payment.objects.filter(provider=money.provider), money)


def _holds(rows, money):
    if money.handles and rows.filter(money.handles).exists():
        return True
    if not money.sibling:
        return False
    # A second report of a payment booked under another id (an intent beside its checkout page).
    no_handle = (Q(stripe_checkout_session_id__isnull=True) & Q(stripe_payment_intent_id__isnull=True)
                 & Q(external_order_id__isnull=True))
    return rows.filter(pk=_digits(money.metadata, "payment_id"),
                       makerspace_id=_digits(money.metadata, "makerspace_id")).exclude(no_handle).exists()


def _disputed_here(makerspace, money):
    """A dispute of money this space holds that the ledger did not take, such as a second capture of a charge."""
    if money.kind != "disputed" or makerspace is None or not money.handles:
        return False
    return rbac.scope_notification_policy(Payment.objects.all(), makerspace_id=makerspace.pk).filter(
        money.handles, provider=money.provider).exists()


@permitted(BOTH | {ARCHIVED_SETTLEMENT})
def report_unbooked(makerspace, money, *, matched=False):
    """Call where no payment (or, with ``matched``, no refund record) took this money."""
    if money is None:
        return
    if matched or _disputed_here(makerspace, money):
        return tell(makerspace, money)
    if names_another_space(makerspace, money) or _known(money):
        return leave_trace(money)
    if ours(money):
        return tell(makerspace, money)
    if money.provider == Payment.Provider.STRIPE and money.kind != "paid" and makerspace is not None:
        from apps.payments.unbooked_identify import ask
        return ask(makerspace, money)
    leave_trace(money)


def leave_trace(money):
    """No notice (it is another space's, or another system's), but a refund or dispute never goes without a line."""
    if money.kind != "paid":
        # In the message itself: the plain log format writes no extra fields.
        logger.warning(
            "payment_money_unmatched provider=%s kind=%s event=%s reference=%s amount_minor=%s currency=%s",
            money.provider, money.kind, money.event_id, money.reference, money.amount_minor, money.currency)


@permitted(BOTH | {ARCHIVED_SETTLEMENT})
def tell(makerspace, money, *, about=None):
    """One audit entry and notice per provider event. ``about`` names the space in the operator's text."""
    with transaction.atomic():
        if makerspace is None:
            if AuditLog.objects.filter(action="payment.money_unbooked", makerspace__isnull=True,
                                       meta__provider_event=money.event_id).exists():
                return
            audit.record(None, "payment.money_unbooked", meta={
                "provider": money.provider, "kind": money.kind, "provider_event": money.event_id,
                "reference": money.reference, "amount_minor": money.amount_minor, "currency": money.currency})
            text = f"{about.name}: {_sentence(money)}" if about else _sentence(money)
            _tell_operator(gettext("Money was reported that could not be booked"), text)
            return
        makerspace = lock_makerspace(makerspace.pk, role="write")
        # Its own key: claiming the event's id would stop a later delivery from ever settling it.
        _row, new = ProcessedStripeEvent.objects.get_or_create(
            makerspace=makerspace, provider=money.provider, stripe_event_id=f"unbooked:{money.once}")
        if not new:
            return
        audit.record(None, "payment.money_unbooked", makerspace=makerspace, target=makerspace, meta={
            "provider": money.provider, "kind": money.kind, "provider_event": money.event_id,
            "reference": money.reference, "amount_minor": money.amount_minor, "currency": money.currency})
        _tell_staff(makerspace, money)


def _sentence(money):
    kind = {"paid": gettext("a payment"), "refunded": gettext("a refund"),
            "disputed": gettext("a dispute")}[money.kind]
    try:
        from decimal import Decimal
        amount = f"{Decimal(money.amount_minor).scaleb(-minor_unit_exponent(money.currency))} {money.currency.upper()}"
    except Exception:  # an unknown currency is still reported, in the provider's smallest unit
        amount = f"{money.amount_minor} {money.currency}"
    return gettext(
        "%(provider)s reports %(kind)s of %(amount)s (reference %(reference)s) that could not be booked here. "
        "Check it in the provider's dashboard and record it by hand.") % {
        "provider": money.provider.title(), "kind": kind, "amount": amount, "reference": money.reference}


def _tell_staff(makerspace, money):
    from apps.integrations.notification_links import local_link
    from apps.makerspaces.platform import module_enabled
    from apps.notifications.emit import emit_notification
    from config.locale_resolution import override_for

    with override_for(makerspace=makerspace):
        title, body = gettext("Money was reported that could not be booked"), _sentence(money)
        if not module_enabled(makerspace, "notifications"):
            _tell_operator(title, f"{makerspace.name}: {body}")
            return
        emit_notification(
            makerspace, event="payment.money_unbooked", level="warning", title=title, body=body,
            url_path=local_link(makerspace, "admin", "payments"),
            readers=lambda user: rbac.can(user, rbac.Action.VIEW_FINANCE, makerspace.pk))


def _tell_operator(title, body):
    def send():
        from apps.backup.operator_notice import notify_superadmins
        # Through the outbox, so a mail server that fails now is tried again.
        notify_superadmins(title, body, event="payment_money_unbooked", queued=True)
    transaction.on_commit(send, robust=True)


def moved_away(makerspace):
    return SourceMigrationGate.objects.filter(
        makerspace=makerspace, state=SourceMigrationGate.State.MIGRATED_OUT).exists()


def report_moved(makerspace, money, *, confirmed=False):
    """``confirmed``: already established as this server's to tell, without ids on the event itself.

    The space has left for good, so nothing here can book it: tell this server's operator, once per event."""
    if money is None or not moved_away(makerspace):
        return
    if not (confirmed or ours(money) or _known(money)):
        return
    with transaction.atomic():
        if AuditLog.objects.filter(action="payment.money_for_moved_space",
                                   meta__provider_event=money.event_id).exists():
            return
        audit.record(None, "payment.money_for_moved_space", meta={
            "space_code": makerspace.public_code, "provider": money.provider, "kind": money.kind,
            "provider_event": money.event_id, "reference": money.reference,
            "amount_minor": money.amount_minor, "currency": money.currency})
        _tell_operator(
            gettext("Money for a space that has moved"),
            gettext("%(space)s has moved to another server. Book this on the new server.") % {
                "space": makerspace.name} + " " + _sentence(money))


def watching_moved(facts):
    """Around a settlement: a refusal by a moved space is reported, and the refusal stands."""
    def decorate(apply):
        @wraps(apply)
        def wrapper(makerspace, event, **kwargs):
            try:
                return apply(makerspace, event, **kwargs)
            except SourceMigrationGateClosed:
                report_moved(makerspace, facts(event))
                raise
        return wrapper
    return decorate
