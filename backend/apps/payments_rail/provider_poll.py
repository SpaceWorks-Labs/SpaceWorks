"""Read-only provider lookups for the gateway poll (lane L5, X18).

Every function here only READS a provider: what happened to a checkout we opened, or to
a refund staff already approved. None creates, approves or cancels anything. Failures
return None so one unreachable provider never stops the sweep.
"""

import logging
from dataclasses import dataclass, field, replace

from apps.payments.method_labels import razorpay_label, stripe_label
from apps.payments.provider_values import provider_value as _get
from apps.payments.refund_policy import provider_capture_for_refund
from apps.payments_rail.failure_log import log_provider_failure

logger = logging.getLogger(__name__)
REFUND_PAGE_SIZE = 100
INTENT_STATUSES = {"succeeded", "canceled", "processing", "requires_action", "requires_capture",
                   "requires_confirmation", "requires_payment_method"}


@dataclass(frozen=True)
class PolledCapture:
    paid: bool
    capture_id: str = ""
    minor: int = 0
    currency: str = ""
    method_label: str = ""
    closed: bool = False
    processing: bool = field(default=False, compare=False)  # money on its way: keep following
    failed_page: str = ""  # a completed page whose delayed debit can never be paid
    paid_at: int = field(default=0, compare=False)  # when the provider says the money was committed
    debit_failed: bool = field(default=False, compare=False)  # the intent is waiting for a new payment


def _status(value, key, allowed):
    status = _get(value, key)
    if not isinstance(status, str) or status not in allowed:
        raise ValueError("Invalid provider status")
    return status


def _moment(value):
    """When the money was committed: the charge's time. Never when the page or intent was opened."""
    charge = _get(value, "latest_charge")
    created = None if charge is None or isinstance(charge, str) else _get(charge, "created")
    return created if type(created) is int and created > 0 else 0


def _charge_time(source, intent_id):
    """A paid page carries no charge: ask its intent. 0 when the provider cannot say."""
    from apps.payments import stripe_client

    try:
        return _moment(stripe_client.retrieve_payment_intent(source, intent_id))
    except Exception:  # noqa: BLE001 - the capture still settles, at the time it is seen
        return 0


def _capture(value, capture_id, amount_key, method_label=""):
    amount, currency = _get(value, amount_key), _get(value, "currency")
    if (not isinstance(capture_id, str) or not capture_id.strip()
            or type(amount) is not int or amount < 0
            or not isinstance(currency, str) or len(currency) != 3 or not currency.isascii()
            or not currency.isalpha()):
        raise ValueError("Invalid provider capture")
    return PolledCapture(True, capture_id, amount, currency, method_label, paid_at=_moment(value))


def _refund_status(row):
    status = _get(row, "status")
    if not isinstance(status, str):  # a missing/garbled status is "cannot say", never a money outcome
        raise ValueError("Invalid provider status")
    # An unrecognised string is "still pending": it must never read as money returned.
    return {"succeeded": "succeeded", "failed": "failed", "canceled": "failed"}.get(status, "pending")


def poll_checkout(payment, source):
    try:
        if payment.provider == payment.Provider.RAZORPAY:
            return _razorpay_checkout(payment, source)
        return _stripe_checkout(payment, source)
    except Exception as exc:  # noqa: BLE001 - provider I/O is best effort by contract
        log_provider_failure(logger, "gateway_poll_checkout_failed", exc, payment_id=payment.pk)
        return None


def _stripe_checkout(payment, source):
    from apps.payments import stripe_client

    session_id = payment.stripe_checkout_session_id or payment.external_order_id
    if session_id:
        options = ({"stripe_account": source.connected_account_id}
                   if source.provider == "connect" and source.connected_account_id else None)
        session = stripe_client.build_client(source).v1.checkout.sessions.retrieve(
            session_id, **({"options": options} if options else {}))
        if _status(session, "payment_status", {"paid", "unpaid", "no_payment_required"}) != "paid":
            # A completed session whose debit is still processing already has its intent;
            # the poll's abandonment keeps it so a late success still matches (PAY-REVIEW).
            intent = _get(session, "payment_intent")
            if _get(session, "status") == "expired" and payment.status != payment.Status.PENDING:
                intent = intent or payment.stripe_payment_intent_id
                return _stripe_intent(source, intent) if intent else PolledCapture(False, closed=True)
            if _get(session, "status") == "complete" and isinstance(intent, str) and intent:
                return _delayed_debit(source, session_id, intent)
            return PolledCapture(False, intent if isinstance(intent, str) else "")
        found = _capture(session, _get(session, "payment_intent"), "amount_total")
        return replace(found, paid_at=_charge_time(source, found.capture_id))
    if payment.stripe_payment_intent_id:
        return _stripe_intent(source, payment.stripe_payment_intent_id)
    return None


def _delayed_debit(source, session_id, intent_id):
    """A completed, unpaid page: its intent says whether the debit is still coming."""
    from apps.payments import stripe_client

    intent = stripe_client.retrieve_payment_intent(source, intent_id)
    status = _status(intent, "status", INTENT_STATUSES)
    if status == "succeeded":
        return _capture(intent, intent_id, "amount_received", stripe_label(intent))
    if status in ("requires_payment_method", "canceled"):
        return PolledCapture(False, intent_id, closed=True, failed_page=session_id)
    return PolledCapture(False, intent_id, processing=status == "processing", paid_at=_moment(intent))


def _stripe_intent(source, intent_id):
    from apps.payments import stripe_client

    intent = stripe_client.retrieve_payment_intent(source, intent_id)
    status = _status(intent, "status", INTENT_STATUSES)
    if status != "succeeded":
        return PolledCapture(False, intent_id, closed=status == "canceled", processing=status == "processing",
                             paid_at=_moment(intent), debit_failed=status in ("requires_payment_method", "canceled"))
    return _capture(intent, intent_id, "amount_received", stripe_label(intent))


def _razorpay_checkout(payment, source):
    from apps.payments.providers import get_provider

    provider = get_provider("razorpay")
    order_id = payment.external_order_id or ""
    closed = False
    if order_id.startswith("order_"):
        items = (provider._request(source, "GET", f"/orders/{order_id}/payments") or {}).get("items") or []
    else:
        link = provider._request(source, "GET", f"/payment_links/{order_id}") or {}
        closed = link.get("status") in {"cancelled", "expired"}
        items = [{"id": row.get("payment_id"), "status": row.get("status"), "amount": row.get("amount"),
                  "currency": row.get("currency") or link.get("currency"), "created_at": row.get("created_at")}
                 for row in link.get("payments") or []]
    for item in items:
        if item.get("status") == "captured" and item.get("id"):
            return PolledCapture(True, item["id"], int(item.get("amount") or 0), str(item.get("currency") or ""),
                                 razorpay_label(item), paid_at=int(item.get("created_at") or 0))
    return PolledCapture(False, closed=closed)


def find_refund(refund, source, require_complete=False):
    """Locate the provider refund our row asked for when the create call's outcome was unknown.

    Returns (external_id, 'succeeded'|'failed'|'pending') or None when the provider has no
    such refund yet. Read-only sweeps also return None on an unknown result.
    Dispatch recovery requires a complete, readable listing before it can resend.
    """
    try:
        capture_id = provider_capture_for_refund(refund)
        if source is None or not capture_id:
            raise ValueError("Missing provider refund lookup anchor")
        wanted = str(refund.pk)
        if refund.provider == "razorpay":
            return _find_razorpay_refund(source, capture_id, wanted)
        return _find_stripe_refund(source, capture_id, wanted, require_complete)
    except Exception as exc:  # noqa: BLE001 - provider I/O is best effort by contract
        if require_complete:
            raise
        log_provider_failure(logger, "gateway_poll_refund_lookup_failed", exc, refund_id=refund.pk)
        return None


def _page_end(rows, seen):
    last_id = _get(rows[-1], "id") if rows else None
    if not isinstance(last_id, str) or not last_id.strip() or last_id in seen:
        raise ValueError("Provider refund listing did not advance")
    seen.add(last_id)
    return last_id


def _find_razorpay_refund(source, capture_id, wanted):
    from apps.payments.providers import get_provider

    provider = get_provider("razorpay")
    path = f"/payments/{capture_id}/refunds"
    skip, seen = 0, set()
    while True:
        url = f"{path}?count={REFUND_PAGE_SIZE}&skip={skip}"
        rows = provider._request(source, "GET", url).get("items")
        if not isinstance(rows, list):
            raise ValueError("Invalid provider refund listing")
        for row in rows:
            if str((row.get("notes") or {}).get("refund_id", "")) == wanted:
                external_id, status = row.get("id"), row.get("status")
                if not isinstance(external_id, str) or not external_id.strip() or not isinstance(status, str):
                    raise ValueError("Invalid provider refund")
                return external_id, {"processed": "succeeded", "failed": "failed"}.get(status, "pending")
        if len(rows) < REFUND_PAGE_SIZE:
            return None
        _page_end(rows, seen)
        skip += len(rows)


def _find_stripe_refund(source, capture_id, wanted, require_complete):
    from apps.payments import stripe_client

    options = ({"stripe_account": source.connected_account_id}
               if source.provider == "connect" and source.connected_account_id else None)
    refunds = stripe_client.build_client(source).v1.refunds
    params = {"payment_intent": capture_id, "limit": REFUND_PAGE_SIZE}
    seen = set()
    while True:
        listing = refunds.list(params=params, **({"options": options} if options else {}))
        rows = _get(listing, "data")
        if not isinstance(rows, list):
            raise ValueError("Invalid provider refund listing")
        found = None
        for row in rows:
            metadata, refund_id = _get(row, "metadata"), _get(row, "id")
            if metadata is None:
                if require_complete:
                    raise ValueError("Invalid provider refund metadata")
                continue
            if str(_get(metadata, "refund_id", "")) == wanted:
                if not isinstance(refund_id, str) or not refund_id.strip():
                    raise ValueError("Invalid provider refund")
                found = refund_id, _refund_status(row)
        if found is not None:
            return found
        has_more = _get(listing, "has_more")
        if has_more is not True:
            if require_complete and has_more is not False:
                raise ValueError("Invalid provider refund pagination")
            return None
        params = {**params, "starting_after": _page_end(rows, seen)}


def poll_refund(refund, source):
    """'succeeded' | 'failed' | 'pending', or None when the provider could not say."""
    try:
        if refund.provider == "razorpay":
            from apps.payments.providers import get_provider
            row = get_provider("razorpay")._request(source, "GET", f"/refunds/{refund.external_refund_id}") or {}
            return {"processed": "succeeded", "failed": "failed"}.get(row.get("status") or "", "pending")
        from apps.payments import stripe_client
        options = ({"stripe_account": source.connected_account_id}
                   if source.provider == "connect" and source.connected_account_id else None)
        row = stripe_client.build_client(source).v1.refunds.retrieve(
            refund.external_refund_id, **({"options": options} if options else {}))
        return _refund_status(row)
    except Exception as exc:  # noqa: BLE001 - provider I/O is best effort by contract
        log_provider_failure(logger, "gateway_poll_refund_failed", exc, refund_id=refund.pk)
        return None
