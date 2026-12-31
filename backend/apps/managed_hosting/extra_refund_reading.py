"""What the audit steps and the provider's refund list say about one extra hosting payment. Pure: no
database, no network."""
from apps.payments.provider_values import provider_dict

FOUND = "managed_hosting.invoice_payment_mismatch"
REQUESTED = "managed_hosting.invoice_extra_refund_requested"
FAILED = "managed_hosting.invoice_extra_refund_failed"
REFUNDED = "managed_hosting.invoice_extra_payment_refunded"
UNCONFIRMED = "managed_hosting.invoice_extra_refund_unconfirmed"
SEEN = "managed_hosting.invoice_extra_refund_seen"
PARTIAL = "managed_hosting.invoice_extra_refund_partial"
REVERSED = "managed_hosting.invoice_extra_refund_reversed"
STEPS = (REQUESTED, FAILED, REFUNDED, UNCONFIRMED, SEEN, PARTIAL, REVERSED)
# Our own mark on a refund at the provider (Stripe metadata, Razorpay notes): the attempt's key.
MARK = "hosting_attempt"
IN_PROGRESS = "another payment operation is in progress"


class Partial(str):
    """"partial", with the amount the provider has already sent back."""

    def __new__(cls, returned_minor):
        made = super().__new__(cls, "partial")
        made.returned_minor = returned_minor
        return made


def attempt_key(invoice_pk, reference, failures):
    return f"hosting-extra-{invoice_pk}-{reference}-{failures}"


def state_of(invoice_pk, reference, steps):
    """Where the refund stands, from its audit steps (oldest first): the last step decides."""
    last = steps[-1] if steps else None
    action = last.action if last else None
    ended = [n for n, row in enumerate(steps) if row.action in (FAILED, REVERSED)]
    failures = len(ended)
    this_attempt = steps[ended[-1] + 1:] if ended else steps
    pending = action in (REQUESTED, SEEN)
    return {
        "refunded": action == REFUNDED, "pending": pending, "unconfirmed": action == UNCONFIRMED,
        "unreadable": action == UNCONFIRMED and bool(last.meta.get("unreadable")),
        "partial": action == PARTIAL,
        "returned_minor": last.meta.get("returned_minor") if action == PARTIAL else None,
        "failures": failures, "attempt": attempt_key(invoice_pk, reference, failures),
        # Somebody was told the money is missing: they are told when it arrives.
        "told": any(row.action in (UNCONFIRMED, PARTIAL) for row in this_attempt),
        "requested_at": last.created_at if pending else None,
        "refunded_at": last.created_at if action == REFUNDED else None,
    }


def outcome_of(status):
    if status in ("succeeded", "processed"):
        return "done"
    return "failed" if status in ("failed", "canceled") else "pending"


def _said(exc):
    try:
        return str(exc.response.json()["error"]["description"]).lower()
    except Exception:  # noqa: BLE001 - no readable refusal says nothing
        return str(getattr(exc, "user_message", "") or "").lower()


def already_refunded(exc):
    """The provider's refusal that says refunds covering the payment exist. Not that they succeeded."""
    said = _said(exc)
    return (getattr(exc, "code", None) == "charge_already_refunded"  # Stripe
            or "fully refunded already" in said or "refund has already been processed" in said)


def refused(exc):
    """True only when the provider really refused this request."""
    status = getattr(exc, "http_status", None) or getattr(getattr(exc, "response", None), "status_code", None)
    return (status is not None and 400 <= status < 500 and status not in (408, 409, 429)
            and IN_PROGRESS not in _said(exc))


def _mark(row):
    notes = row.get("metadata") or row.get("notes") or {}
    if not isinstance(notes, dict):
        notes = provider_dict(notes)
    return notes.get(MARK) if isinstance(notes, dict) else None  # Razorpay: [] when empty


def classify(rows, item):
    """"done", "pending", "failed" (our own attempt), "partial" or "none". Sets item["any_failed"].

    Our attempt is known by its mark, never by counting failures."""
    rows = [provider_dict(row) for row in rows]
    states = [(outcome_of(row.get("status")), row) for row in rows]
    done = [row for state, row in states if state == "done"]
    returned = sum(row.get("amount") or 0 for row in done)
    mine = {state for state, row in states if item.get("attempt") and _mark(row) == item["attempt"]}
    item["any_failed"] = any(state == "failed" for state, _ in states)
    amount = item.get("amount_minor")
    if done and (returned >= amount if amount is not None else "done" in mine):
        return "done"
    if any(state == "pending" for state, _ in states):
        return "pending"
    if "failed" in mine and "done" not in mine:
        return "failed"
    return Partial(returned) if done else "none"
