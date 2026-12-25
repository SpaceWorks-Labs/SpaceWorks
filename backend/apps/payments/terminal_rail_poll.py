"""Pages left open on charges that are no longer owed (decision 2268).

Staff settle, waive or cancel a charge at once; closing its provider page can fail, take too long
or never run, and the webhook that would report money taken on it can be lost. The gateway poll
therefore keeps asking about every such page until the provider confirms it can take no money:
money found on it is flagged for staff exactly as its webhook would, otherwise it is closed.
Nothing here is done under a row lock while the provider is being called.
"""

import time
from datetime import timedelta

from django.db import transaction
from django.db.models import CharField, Exists, OuterRef, Q
from django.db.models.functions import Cast

from apps.audit import services as audit
from apps.audit.models import AuditLog
from apps.core.lock_order import lock_audited_rows
from apps.payments.event_payouts.tasks import page
from apps.payments.models import Payment

SETTLED = (Payment.Status.CANCELED, Payment.Status.PAID_OFFLINE, Payment.Status.WAIVED)
RECENT_FOR = timedelta(days=7)
# One sweep goes on until the time is used, a page at a time; the row cap keeps quick answers
# well inside the providers' request limits.
SWEEP_SECONDS = 60
SWEEP_MAX = 200


def settled_turns(key, attempts, now, batch):
    """Charges to ask about in this sweep: pages of `settled_turn` until the budget is used."""
    started, seen = time.monotonic(), set()
    while len(seen) < SWEEP_MAX and time.monotonic() - started < SWEEP_SECONDS:
        fresh = [pk for pk in settled_turn(key, attempts, now, batch) if pk not in seen]
        if not fresh:
            return
        for pk in fresh:
            seen.add(pk)
            yield pk


def confirmed_closures(makerspace_id, payment_id):
    return AuditLog.objects.filter(
        makerspace_id=makerspace_id, target_type="payments.payment", target_id=payment_id,
        action="payment.checkout_abandoned", meta__provider_confirmed_closed=True,
    )


def settled_attempts(spaces):
    # A local expiry stamp is no proof: a failed Razorpay close stamps it too, and it can mean
    # only that a native attempt stopped being polled. Only a confirmed closure ends the retries.
    live = Q(stripe_checkout_session_id__isnull=False) | Q(stripe_payment_intent_id__isnull=False) | Q(
        external_order_id__isnull=False,
    )
    closures = confirmed_closures(OuterRef("makerspace_id"), Cast(OuterRef("pk"), output_field=CharField()))
    return (Payment.objects.filter(makerspace__in=spaces, status__in=SETTLED)
            .exclude(provider=Payment.Provider.UNCLAIMED).filter(live, ~Exists(closures)))


def settled_turn(key, attempts, now, limit):
    """Whom to ask about this sweep. Some pages can never be confirmed closed (a native order has
    no cancel call; credentials get removed) and are asked about for good, so charges settled
    lately take their turn first and the older ones share what is left, never less than one."""
    since = now - RECENT_FOR
    older = attempts.filter(updated_at__lt=since)
    waiting = older.exists()
    ids = page(key, attempts.filter(updated_at__gte=since), limit=limit - 1 if waiting else limit)
    return ids + page(f"{key}:older", older, limit=limit - len(ids)) if waiting else ids


def flag_settled_capture(payment, result, event_id):
    """Money on a charge already cancelled, waived or paid offline. Caller holds the Payment lock."""
    from apps.payments.online_settlement import flag_terminal_capture
    from apps.payments.terminal_settlement import (
        handle_razorpay_paid_after_terminal, handle_stripe_paid_after_terminal,
    )

    flag_terminal_capture(payment, provider=payment.provider, capture_id=result.capture_id,
                          event_id=event_id, minor=result.minor, currency=result.currency)
    if payment.provider == Payment.Provider.STRIPE:
        handle_stripe_paid_after_terminal(payment, event_id=event_id, intent_id=result.capture_id)
    else:
        handle_razorpay_paid_after_terminal(payment, event_id=event_id, payment_id=result.capture_id,
                                            amount_minor=result.minor, currency=result.currency)


def native_order(payment):
    """A native Razorpay order: the provider has no page and no way to close it."""
    return (payment.provider == Payment.Provider.RAZORPAY
            and payment.online_rail == Payment.OnlineRail.NATIVE_PAYMENT_INTENT)


def report_unverifiable(payment):
    """An open page whose provider credentials are gone can be neither closed nor asked about,
    and its webhook cannot be verified: finance staff are told, once, to check it there."""
    if native_order(payment):
        return
    with transaction.atomic():
        rows = Payment.objects.select_related("makerspace").filter(pk=payment.pk)
        locked = lock_audited_rows(rows, role="write", of=("self",)).get()
        if AuditLog.objects.filter(makerspace_id=locked.makerspace_id, target_type="payments.payment",
                                   target_id=str(locked.pk), action="payment.checkout_unverifiable").exists():
            return
        audit.record(None, "payment.checkout_unverifiable", makerspace=locked.makerspace, target=locked)
        from apps.payments.notifications_l5 import notify_checkout_unverifiable

        notify_checkout_unverifiable(locked)


def close_settled_page(payment, result):
    """One retry for a page with no money on it. `result` is what the provider just answered."""
    from apps.payments.reconciliation_rail import close_rail_unlocked

    if result is None:  # nothing is known about the page, so it is asked about again next sweep
        return False
    if not (result.closed or result.failed_page):
        rail = close_rail_unlocked(payment, require_remote_close=True)
        if not rail.closed:
            return False
        Payment.objects.filter(pk=payment.pk).update(stripe_checkout_session_expired_at=rail.expired_at)
    return record_confirmed_closure(payment.pk)


def record_confirmed_closure(payment_id):
    with transaction.atomic():
        rows = Payment.objects.select_related("makerspace").filter(pk=payment_id)
        payment = lock_audited_rows(rows, role="write", of=("self",)).get()
        if payment.status == Payment.Status.PENDING or confirmed_closures(
            payment.makerspace_id, str(payment.pk),
        ).exists():
            return False
        # Keep the handles so a later provider webhook can still match the charge.
        audit.record(None, "payment.checkout_abandoned", makerspace=payment.makerspace, target=payment,
                     meta={"provider": payment.provider, "provider_confirmed_closed": True})
    return True
