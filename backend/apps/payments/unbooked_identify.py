"""Whose money an unmatched Stripe refund or dispute is, asked of its PaymentIntent (decision 2473).

Stripe copies an intent's metadata to its charge, never to a refund or a dispute. The intent is read once, in a
task, outside any transaction. A dispute that cannot be read is told anyway, because it has a deadline.
"""

import logging
from dataclasses import replace

from django.db import transaction
from django.db.models import Q

from apps.core.lock_order import lock_makerspace
from apps.makerspaces.models import Makerspace
from apps.payments.models import MakerspacePaymentSettings, Payment
from apps.payments.models_settings import PlatformStripeConnectSettings
from apps.payments.provider_time import locked_provider_time
from apps.payments.provider_values import provider_value as _value
from apps.payments.resolution import PaymentSource, stripe_keys_retained
from apps.payments.stripe_client import retrieve_payment_intent
from apps.payments.unbooked_money import leave_trace, moved_away, names_another_space, ours, report_moved, tell
from apps.payments.unbooked_money_facts import Money
from apps.tenant_migration.gate_errors import SourceMigrationGateClosed

logger = logging.getLogger(__name__)
FACTS = ("kind", "event_id", "reference", "amount_minor", "currency", "once", "intent", "account")


def ask(makerspace, money):
    """Queue the question once the webhook's own work is committed.

    While the space is paused for a move this raises, so the event is refused and the provider sends it again.
    A space that has moved away refuses it too, but is asked about first: Connect events never reach the new server.
    """
    facts = {name: getattr(money, name) for name in FACTS}

    def send():
        from apps.payments.tasks import identify_unbooked_task
        try:
            identify_unbooked_task.delay(makerspace_id=makerspace.pk, facts=facts)
        except Exception as exc:  # no queue: the same answer as an intent that cannot be read
            logger.warning("payment_money_identify_not_queued", extra={"failure_type": type(exc).__name__})
            identify(makerspace.pk, facts, read=False)

    try:
        with transaction.atomic():
            lock_makerspace(makerspace.pk, role="write")
    except SourceMigrationGateClosed:
        if moved_away(makerspace):
            send()  # now: the refusal leaves no commit to wait for
        raise
    transaction.on_commit(send, robust=True)


def identify(makerspace_id, facts, *, read=True):
    makerspace = Makerspace.objects.filter(pk=makerspace_id).first()
    if makerspace is None:
        return
    money = Money(provider=Payment.Provider.STRIPE, metadata={}, handles=Q(), **facts)
    metadata = _intent_metadata(makerspace, money) if read and money.intent else None
    if metadata is not None:
        money = replace(money, metadata=metadata)
        if not ours(money) or names_another_space(makerspace, money):
            return leave_trace(money)
    elif money.kind != "disputed":
        return leave_trace(money)
    if moved_away(makerspace):
        return report_moved(makerspace, money, confirmed=True)  # once per event, however often it is sent
    try:
        tell(makerspace, money)
    except SourceMigrationGateClosed:
        # Paused since the webhook was answered, so the provider will not send it again: the operator hears it.
        tell(None, money, about=makerspace)


def _intent_metadata(makerspace, money):
    """Our ids on the intent ({} when it carries none), or None when Stripe could not be asked."""
    try:
        source = _account_source(makerspace, money.account)
        if source is None:
            return None
        with locked_provider_time():  # one short attempt, no retries
            intent = retrieve_payment_intent(source, money.intent)
        metadata = _value(intent, "metadata") or {}
        return {key: _value(metadata, key) for key in ("payment_id", "makerspace_id") if _value(metadata, key)}
    except Exception as exc:  # the text of a provider error can carry the request
        logger.warning("payment_money_intent_unreadable", extra={"failure_type": type(exc).__name__})
        return None


def _account_source(makerspace, account):
    """The keys of the account that sent the event, whatever the space collects with today."""
    if account:
        platform = PlatformStripeConnectSettings.load()
        if not platform.is_configured:
            return None
        return PaymentSource("connect", platform.get_stripe_secret_key(), "", connected_account_id=account)
    merchant = MakerspacePaymentSettings.objects.filter(makerspace=makerspace).first()
    if merchant is None or not stripe_keys_retained(merchant):
        return None
    return PaymentSource("raw", merchant.get_stripe_secret_key(), "")
