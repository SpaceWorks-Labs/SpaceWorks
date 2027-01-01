"""Money a provider reports that this server cannot book is shown to a person, never only answered (decision 2464).

Two cases. A signed money event that matches no payment is answered as before and leaves one audit entry and one
notice per provider event: to the space's finance staff, or to the platform operator when no space is known. For a
space that has moved to another server the event stays refused, and the operator of this server is told once.
Only events that carry our payment or space id count: a shared provider account also reports other apps' money.
"""

from functools import wraps

from django.db import transaction
from django.db.models import Q
from django.utils.translation import gettext

from apps.accounts import rbac
from apps.audit import services as audit
from apps.audit.models import AuditLog
from apps.core.lock_order import lock_makerspace
from apps.payments.models import Payment, ProcessedStripeEvent
from apps.payments.money import minor_unit_exponent
from apps.payments.provider_values import provider_value as _value
from apps.payments.unbooked_money_facts import razorpay_money, stripe_money  # noqa: F401  (callers import here)
from apps.space_controls.write_policy import ARCHIVED_SETTLEMENT, BOTH, permitted
from apps.tenant_migration.gate_errors import SourceMigrationGateClosed
from apps.tenant_migration.models_source_gate import SourceMigrationGate


def _digits(metadata, key):
    value = str(_value(metadata or {}, key) or "")
    return int(value) if value.isdigit() and len(value) < 19 else None


def ours(money):
    return any(_digits(money.metadata, key) is not None for key in ("payment_id", "makerspace_id"))


def _known(money):
    """Whether some payment here already holds this money's provider ids, in whichever space."""
    rows = Payment.objects.filter(provider=money.provider)
    if money.handles and rows.filter(money.handles).exists():
        return True
    if not money.sibling:
        return False
    # A second report of a payment booked under another id (an intent beside its checkout page).
    no_handle = (Q(stripe_checkout_session_id__isnull=True) & Q(stripe_payment_intent_id__isnull=True)
                 & Q(external_order_id__isnull=True))
    return rows.filter(pk=_digits(money.metadata, "payment_id"),
                       makerspace_id=_digits(money.metadata, "makerspace_id")).exclude(no_handle).exists()


@permitted(BOTH | {ARCHIVED_SETTLEMENT})
def report_unbooked(makerspace, money, *, matched=False):
    """Call where no payment (or, with ``matched``, no refund record) took this money."""
    if money is None or (not matched and (not ours(money) or _known(money))):
        return
    with transaction.atomic():
        if makerspace is None:
            if AuditLog.objects.filter(action="payment.money_unbooked", makerspace__isnull=True,
                                       meta__provider_event=money.event_id).exists():
                return
            audit.record(None, "payment.money_unbooked", meta={
                "provider": money.provider, "kind": money.kind, "provider_event": money.event_id,
                "reference": money.reference, "amount_minor": money.amount_minor, "currency": money.currency})
            _tell_operator(gettext("Money was reported that could not be booked"), _sentence(money))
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
        notify_superadmins(title, body, event="payment_money_unbooked")
    transaction.on_commit(send, robust=True)


def moved_away(makerspace):
    return SourceMigrationGate.objects.filter(
        makerspace=makerspace, state=SourceMigrationGate.State.MIGRATED_OUT).exists()


def report_moved(makerspace, money):
    """The space has left for good, so nothing here can book it: tell this server's operator, once per event."""
    if money is None or not moved_away(makerspace):
        return
    if not ours(money) and not _known(money):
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
