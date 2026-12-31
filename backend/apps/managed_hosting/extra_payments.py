"""Money that arrived for an invoice that was already settled or void: the operator sees it and may
send it back. Nothing is refunded without that press (decision 2274).

The request is written down before the money moves; "refunded" is written only when the provider says
so, and the hourly lookup reads a refund that is still on its way. A refund the provider still does not
show after an hour is "unconfirmed", not failed: the lookup keeps asking, and pressing again repeats the
same request under the same key. Only a refusal the provider really gave, or our own refund failing
there, starts a new key. "Refunded" is read for 45 more days, because a refund can still fail."""
import logging
from datetime import timedelta

import requests
from django.core.cache import cache
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext
from rest_framework.exceptions import NotFound

from apps.audit import services as audit
from apps.audit.models import AuditLog
from apps.core.lock_order import lock_audited_rows
from apps.makerspaces.lifecycle_authority import require_platform_superadmin
from apps.payments.provider_values import provider_dict
from apps.space_controls.errors import SpaceControlConflict

from .extra_refund_reading import (
    ACTIONS, FAILED, FOUND, MARK, MAY_FOLLOW, PARTIAL, REFUNDED, REQUESTED, REVERSED, SEEN, STEPS, UNCONFIRMED,
    already_refunded, attempt_key, classify, outcome_of, refused, state_name, state_of,
)
from .models import HostingInvoice, HostingInvoiceReceipt, PlatformHostingBillingSettings

logger = logging.getLogger(__name__)
PREFIX = "invoice_"  # reason of money for a closed invoice: "invoice_paid" or "invoice_void"
# A refund the provider does not show this long after the request is told to staff as unconfirmed.
UNKNOWN_AFTER = timedelta(hours=1)
UNREADABLE_AFTER = timedelta(days=1)  # the list could not be read at all for this long
LATE_FAILURE_WINDOW = timedelta(days=45)  # a made refund can still fail; it is read once a day
def extra_payments_for(invoices):
    """{invoice pk: [payment]} with a fixed number of queries for a whole list.

    Money flagged on a closed invoice is extra. A wrong-amount payment on an open one becomes extra
    once the invoice is closed by something else."""
    by_id = {invoice.pk: invoice for invoice in invoices}
    rows = AuditLog.objects.filter(action__in=(FOUND, *STEPS),
                                   target_id__in=[str(pk) for pk in by_id]).order_by("pk")
    settled = set(HostingInvoiceReceipt.objects.filter(invoice_id__in=by_id).values_list("invoice_id", "reference"))
    found, history = {}, {}
    for row in rows:
        key = (int(row.target_id), str(row.meta.get("reference") or ""))
        if row.action != FOUND:
            history.setdefault(key, []).append(row)
            continue
        closed = by_id[key[0]].status != HostingInvoice.Status.OPEN
        if str(row.meta.get("reason") or "").startswith(PREFIX) or (closed and key not in settled):
            found[key] = {"reference": key[1], "method": row.meta.get("method") or "",
                          "amount_minor": row.meta.get("paid_amount_minor"),
                          "currency": row.meta.get("paid_currency") or by_id[key[0]].currency}
    out = {pk: [] for pk in by_id}
    for key, item in found.items():
        out[key[0]].append({**item, **state_of(*key, history.get(key, []))})
    return out


def _item(invoice, reference):
    found = extra_payments_for([invoice])[invoice.pk] if invoice else []
    return next((row for row in found if row["reference"] == reference), None)


def _partial_refusal():
    return SpaceControlConflict("refund_partial", gettext(
        "Part of this payment was already refunded at the provider. Refund the rest there."))


def refund_extra_payment(actor, invoice_id, reference):
    require_platform_superadmin(actor)
    invoice = HostingInvoice.objects.filter(pk=invoice_id).first()
    first = _item(invoice, reference)
    if first is None:
        raise NotFound()
    if first["unconfirmed"] or first["partial"]:
        # Before every repeat, read. The key may be forgotten by now (Stripe: 24 hours), so a repeat can be
        # a new request. That is safe only because the whole payment is asked back and the provider refuses
        # more than was paid; revisit this if partial refunds are ever offered.
        try:
            known = _read(PlatformHostingBillingSettings.load(), first)
        except Exception as exc:  # noqa: BLE001 - nothing is sent blind
            logger.warning("hosting_extra_refund_unchecked", extra={
                "hosting_invoice_id": invoice.pk, "error_class": type(exc).__name__})
            raise SpaceControlConflict("refund_unchecked", gettext(
                "The payment provider could not be asked about the first request, so nothing was sent. "
                "Try again later.")) from exc
        _finish(actor, invoice, reference, known, **_of(first))
        if known == "partial":
            raise _partial_refusal()
        if known in ("done", "pending"):
            return invoice
    with transaction.atomic():
        lock_audited_rows(HostingInvoice.objects.filter(pk=invoice_id), role="lock_only").get()
        item = _item(invoice, reference)
        if item["refunded"]:
            raise SpaceControlConflict("already_refunded", gettext("This payment has already been refunded."))
        if item["pending"]:
            raise SpaceControlConflict("refund_pending", gettext(
                "A refund of this payment was already sent. Waiting for the provider."))
        audit.record(actor, "managed_hosting.invoice_extra_refund_requested", makerspace=invoice.makerspace,
                     target=invoice, meta={"reference": reference, "amount_minor": item["amount_minor"],
                                           "currency": item["currency"]})
    outcome = _send(PlatformHostingBillingSettings.load(), invoice, item)  # outside the lock
    _finish(actor, invoice, reference, outcome, **_of(item))
    if outcome == "failed":
        raise SpaceControlConflict("refund_refused", gettext(
            "The payment provider did not make the refund. Check the payment at the provider."))
    if outcome == "partial":
        raise _partial_refusal()
    if outcome == "unconfirmed":
        raise SpaceControlConflict("refund_not_confirmed", gettext(
            "The payment provider did not take the repeated request, and the first one is still not "
            "confirmed. Check the payment at the provider."))
    return invoice


def _of(item):
    """The attempt an answer was read for, so it is written on no other one."""
    return {"attempt": item["attempt"]} if item.get("attempt") else {}


def _finish(actor, invoice, reference, outcome, attempt=None):
    """Write each answer once, on the attempt it belongs to; anything else stays as it is."""
    if outcome not in ACTIONS:
        return
    with transaction.atomic():
        lock_audited_rows(HostingInvoice.objects.filter(pk=invoice.pk), role="lock_only").get()
        item = _item(invoice, reference)
        if item is None or state_name(item) not in MAY_FOLLOW[outcome]:
            return
        if attempt and item["attempt"] != attempt:  # a new attempt started while this one was being read
            return
        meta = {"reference": reference, "amount_minor": item["amount_minor"], "currency": item["currency"]}
        if outcome == "partial":
            meta["returned_minor"] = getattr(outcome, "returned_minor", None)
        if outcome == "done" and hasattr(outcome, "failed_seen"):
            meta["failed_seen"] = outcome.failed_seen
        if outcome == "unreadable":
            meta["unreadable"] = True
        audit.record(actor, ACTIONS[outcome], makerspace=invoice.makerspace, target=invoice, meta=meta)
    # A refusal at the press is on the operator's screen; what is found later is told, after the record is saved.
    slot = f"{reference}:{item['failures']}"
    if outcome == "failed" and actor is None:
        _tell(invoice, f"refund:{slot}")
    elif outcome in ("unconfirmed", "unreadable", "partial", "reversed"):
        _tell(invoice, f"refund-{outcome}:{slot}")
    elif outcome == "done" and item["told"]:
        _tell(invoice, f"refund-made:{slot}")


def _tell(invoice, slot):
    from .billing_notices import notify

    try:
        notify(invoice, "refund_made" if slot.startswith("refund-made:") else "refund_failed", slot=slot)
    except Exception as exc:  # noqa: BLE001 - the recorded failure stands; the billing screen shows it
        logger.error("hosting_extra_refund_notice_failed", extra={
            "hosting_invoice_id": invoice.pk, "error_class": type(exc).__name__})


def _recently_made(item):
    return bool(item.get("refunded")) and timezone.now() - item["refunded_at"] <= LATE_FAILURE_WINDOW


def pending_refunds():
    """[(invoice, reference)] of every refund not finally answered, or made recently enough to fail."""
    ids = {int(pk) for pk in AuditLog.objects.filter(action=REQUESTED).values_list("target_id", flat=True)}
    invoices = list(HostingInvoice.objects.filter(pk__in=ids).order_by("pk"))
    found = extra_payments_for(invoices)
    return [(invoice, item["reference"]) for invoice in invoices for item in found[invoice.pk]
            if item["pending"] or item["unconfirmed"] or item["partial"] or _recently_made(item)]


def _follow_made(settings_row, invoice, item):
    """A refund reported as made can still fail (closed account, low balance): read it once a day."""
    key = f"hosting-extra-made:{invoice.pk}:{item['reference']}"
    if not _recently_made(item) or not cache.add(key, 1, 23 * 60 * 60):
        return
    outcome = _read(settings_row, item)  # an unreadable list too is asked again only the next day
    seen = item.get("failed_seen")  # None: recorded from our own request's answer, so only its own failure counts
    failed = item.get("own_failed") or seen is not None and set(item.get("unmarked_failed", ())) - set(seen)
    if outcome not in ("done", "pending") and failed:
        _finish(None, invoice, item["reference"], "reversed", **_of(item))


def follow_refund(settings_row, invoice, reference):
    item = _item(invoice, reference)
    if item is None:
        return
    if item.get("refunded"):
        return _follow_made(settings_row, invoice, item)
    if not (item.get("pending") or item.get("unconfirmed") or item.get("partial")):
        return
    asked, attempt = item.get("requested_at"), item.get("attempt")
    try:
        outcome = _read(settings_row, item)
    except Exception:
        # A day without an answer, counted from the last good reading (or the request, if there was none).
        if asked and timezone.now() - max(asked, cache.get(f"hosting-extra-read:{attempt}") or asked) >= UNREADABLE_AFTER:
            _finish(None, invoice, reference, "unreadable", **_of(item))
        raise
    if attempt:
        cache.set(f"hosting-extra-read:{attempt}", timezone.now(), int(LATE_FAILURE_WINDOW.total_seconds()))
    if outcome == "none" and (item.get("partial") or item.get("unreadable")
                              or item.get("pending") and timezone.now() - asked >= UNKNOWN_AFTER):
        outcome = "unconfirmed"
    _finish(None, invoice, reference, outcome, **_of(item))


def _razorpay(settings_row, method, path, **kwargs):
    from .online_lookup import TIMEOUT

    response = method(f"https://api.razorpay.com/v1/{path}", timeout=TIMEOUT,
                      auth=(settings_row.razorpay_key_id, settings_row.secret("razorpay_key_secret")), **kwargs)
    response.raise_for_status()
    return response.json()


def _send(settings_row, invoice, item):
    """"done", "pending", "failed", "partial", "unconfirmed", or "unknown" when the answer was lost."""
    from .online_lookup import stripe_api

    reference = item["reference"]
    repeat = item.get("unconfirmed") or item.get("partial")
    key = item["attempt"] = attempt_key(invoice.pk, reference, item["failures"])
    amount = {} if item["amount_minor"] is None else {"amount": item["amount_minor"]}
    try:
        if item["method"] == "online_razorpay":
            made = _razorpay(settings_row, requests.post, f"payments/{reference}/refund",
                             json={**amount, "notes": {MARK: key}}, headers={"X-Refund-Idempotency": key})
        else:
            made = provider_dict(stripe_api(settings_row).refunds.create(
                params={"payment_intent": reference, **amount, "metadata": {MARK: key}},
                options={"idempotency_key": key}))
        return outcome_of(made.get("status"))
    except Exception as exc:
        logger.warning("hosting_extra_refund_failed", extra={
            "hosting_invoice_id": invoice.pk, "error_class": type(exc).__name__})
        # "Already refunded" is a refusal too, and never says the money went back: the list does.
        already = already_refunded(exc)
        said_no = already or refused(exc)
    try:
        known = _read(settings_row, item)
    except Exception:  # noqa: BLE001 - the hourly lookup asks again
        return "unknown"
    if known != "none":
        return known
    if not said_no:
        return "unknown"
    if repeat:  # the first request was never answered; refusing its repeat does not answer it
        return "unconfirmed"
    return "unknown" if already else "failed"


def _read(settings_row, item):
    """What the provider's own refunds of this payment say (see `classify`)."""
    from .online_lookup import stripe_api

    reference = item["reference"]
    if item["method"] == "online_razorpay":
        rows = []
        for page in range(10):  # the list gives 10 unless asked, and 100 at most
            got = _razorpay(settings_row, requests.get, f"payments/{reference}/refunds",
                            params={"count": 100, "skip": 100 * page}).get("items") or []
            rows += got
            if len(got) < 100:
                break
    else:
        rows = provider_dict(stripe_api(settings_row).refunds.list(
            params={"payment_intent": reference, "limit": 100})).get("data") or []
    return classify(rows, item)
