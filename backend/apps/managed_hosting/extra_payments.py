"""Money that arrived for an invoice that was already settled or void: the operator sees it and may
send it back. Nothing is refunded without that press (decision 2274).

The request is written down before the money moves; "refunded" is written only when the provider says
so, and the hourly lookup reads a refund that is still on its way. A refund the provider still does not
show after an hour is "unconfirmed", not failed: the lookup keeps asking, and pressing again repeats the
same request under the same key. Only a refusal the provider really gave starts a new key."""
import logging
from datetime import timedelta

import requests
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

from .models import HostingInvoice, HostingInvoiceReceipt, PlatformHostingBillingSettings

logger = logging.getLogger(__name__)
FOUND = "managed_hosting.invoice_payment_mismatch"
REQUESTED = "managed_hosting.invoice_extra_refund_requested"
FAILED = "managed_hosting.invoice_extra_refund_failed"
REFUNDED = "managed_hosting.invoice_extra_payment_refunded"
UNCONFIRMED = "managed_hosting.invoice_extra_refund_unconfirmed"
PREFIX = "invoice_"  # reason of money for a closed invoice: "invoice_paid" or "invoice_void"
# A refund the provider does not show this long after the request is told to staff as unconfirmed.
UNKNOWN_AFTER = timedelta(hours=1)


def extra_payments_for(invoices):
    """{invoice pk: [payment]} with a fixed number of queries for a whole list.

    Money flagged on a closed invoice is extra. A wrong-amount payment on an open one becomes extra
    once the invoice is closed by something else."""
    by_id = {invoice.pk: invoice for invoice in invoices}
    rows = AuditLog.objects.filter(action__in=(FOUND, REQUESTED, FAILED, REFUNDED, UNCONFIRMED),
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
        steps = history.get(key, [])
        refunded = any(row.action == REFUNDED for row in steps)
        pending = not refunded and bool(steps) and steps[-1].action == REQUESTED
        unconfirmed = not refunded and bool(steps) and steps[-1].action == UNCONFIRMED
        out[key[0]].append({**item, "refunded": refunded, "pending": pending, "unconfirmed": unconfirmed,
                            "silences": sum(row.action == UNCONFIRMED for row in steps),
                            "failures": sum(row.action == FAILED for row in steps),
                            "requested_at": steps[-1].created_at if pending else None})
    return out


def _item(invoice, reference):
    found = extra_payments_for([invoice])[invoice.pk] if invoice else []
    return next((row for row in found if row["reference"] == reference), None)


def refund_extra_payment(actor, invoice_id, reference):
    require_platform_superadmin(actor)
    invoice = HostingInvoice.objects.filter(pk=invoice_id).first()
    if _item(invoice, reference) is None:
        raise NotFound()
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
    _finish(actor, invoice, reference, outcome)
    if outcome == "failed":
        raise SpaceControlConflict("refund_refused", gettext(
            "The payment provider did not make the refund. Check the payment at the provider."))
    return invoice


def _finish(actor, invoice, reference, outcome):
    """Write each answer once; anything else stays "sent, waiting for the provider"."""
    if outcome not in ("done", "failed", "unconfirmed"):
        return
    with transaction.atomic():
        lock_audited_rows(HostingInvoice.objects.filter(pk=invoice.pk), role="lock_only").get()
        item = _item(invoice, reference)
        if item is None or not (item["pending"] or item["unconfirmed"] and outcome != "unconfirmed"):
            return
        meta = {"reference": reference, "amount_minor": item["amount_minor"], "currency": item["currency"]}
        if outcome == "done":
            audit.record(actor, "managed_hosting.invoice_extra_payment_refunded", makerspace=invoice.makerspace,
                         target=invoice, meta=meta)
        elif outcome == "failed":
            audit.record(actor, "managed_hosting.invoice_extra_refund_failed", makerspace=invoice.makerspace,
                         target=invoice, meta=meta)
        else:
            audit.record(actor, "managed_hosting.invoice_extra_refund_unconfirmed", makerspace=invoice.makerspace,
                         target=invoice, meta=meta)
    # A refusal at the press is on the operator's screen; one found later is told, after the record is saved.
    if outcome == "failed" and actor is None:
        _tell(invoice, f"refund:{reference}:{item['failures']}")
    elif outcome == "unconfirmed":
        _tell(invoice, f"refund-unconfirmed:{reference}:{item['silences']}")


def _tell(invoice, slot):
    from .billing_notices import notify

    try:
        notify(invoice, "refund_failed", slot=slot)
    except Exception as exc:  # noqa: BLE001 - the recorded failure stands; the billing screen shows it
        logger.error("hosting_extra_refund_notice_failed", extra={
            "hosting_invoice_id": invoice.pk, "error_class": type(exc).__name__})


def pending_refunds():
    """[(invoice, reference)] of every refund the provider has not finally answered."""
    ids = {int(pk) for pk in AuditLog.objects.filter(action=REQUESTED).values_list("target_id", flat=True)}
    invoices = list(HostingInvoice.objects.filter(pk__in=ids).order_by("pk"))
    found = extra_payments_for(invoices)
    return [(invoice, item["reference"]) for invoice in invoices for item in found[invoice.pk]
            if item["pending"] or item["unconfirmed"]]


def follow_refund(settings_row, invoice, reference):
    item = _item(invoice, reference)
    if item is None or not (item["pending"] or item["unconfirmed"]):
        return
    outcome = _read(settings_row, item)
    if outcome == "none" and item["pending"] and timezone.now() - item["requested_at"] >= UNKNOWN_AFTER:
        outcome = "unconfirmed"
    _finish(None, invoice, reference, outcome)


def _outcome(status):
    if status in ("succeeded", "processed"):
        return "done"
    return "failed" if status in ("failed", "canceled") else "pending"


def _already_refunded(exc):
    """The provider's own refusal that says the money already went back."""
    if getattr(exc, "code", None) == "charge_already_refunded":  # Stripe
        return True
    try:
        said = str(exc.response.json()["error"]["description"]).lower()
    except Exception:  # noqa: BLE001 - no readable refusal is not this one
        return False
    return "fully refunded already" in said


def _razorpay(settings_row, method, path, **kwargs):
    from .online_lookup import TIMEOUT

    response = method(f"https://api.razorpay.com/v1/{path}", timeout=TIMEOUT,
                      auth=(settings_row.razorpay_key_id, settings_row.secret("razorpay_key_secret")), **kwargs)
    response.raise_for_status()
    return response.json()


def _send(settings_row, invoice, item):
    """"done", "pending", "failed", or "unknown" when the answer was lost."""
    from .online_lookup import stripe_api

    reference = item["reference"]
    key = f"hosting-extra-{invoice.pk}-{reference}-{item['failures']}"
    amount = {} if item["amount_minor"] is None else {"amount": item["amount_minor"]}
    try:
        if item["method"] == "online_razorpay":
            made = _razorpay(settings_row, requests.post, f"payments/{reference}/refund", json=amount,
                             headers={"X-Refund-Idempotency": key})
        else:
            made = provider_dict(stripe_api(settings_row).refunds.create(
                params={"payment_intent": reference, **amount}, options={"idempotency_key": key}))
        return _outcome(made.get("status"))
    except Exception as exc:
        logger.warning("hosting_extra_refund_failed", extra={
            "hosting_invoice_id": invoice.pk, "error_class": type(exc).__name__})
        if _already_refunded(exc):
            return "done"
        status = getattr(exc, "http_status", None) or getattr(getattr(exc, "response", None), "status_code", None)
        refused = status is not None and 400 <= status < 500 and status not in (408, 409, 429)
    try:
        known = _read(settings_row, item)  # "already refunded" is a refusal too
    except Exception:  # noqa: BLE001 - the hourly lookup asks again
        return "unknown"
    if known == "none":
        return "failed" if refused else "unknown"
    return known


def _read(settings_row, item):
    """What the provider's own refunds of this payment say: "done", "pending", "failed" or "none"."""
    from .online_lookup import stripe_api

    reference = item["reference"]
    if item["method"] == "online_razorpay":
        rows = _razorpay(settings_row, requests.get, f"payments/{reference}/refunds").get("items") or []
    else:
        rows = provider_dict(stripe_api(settings_row).refunds.list(
            params={"payment_intent": reference, "limit": 100})).get("data") or []
    rows = [provider_dict(row) for row in rows]
    done = [row for row in rows if _outcome(row.get("status")) == "done"]
    if done and sum(row.get("amount") or 0 for row in done) >= (item["amount_minor"] or 0):
        return "done"
    if any(_outcome(row.get("status")) == "pending" for row in rows):
        return "pending"
    failures = sum(_outcome(row.get("status")) == "failed" for row in rows)
    if failures == len(rows) and failures <= item["failures"]:
        return "none"  # nothing but earlier attempts: this one is not there (yet)
    return "failed"
