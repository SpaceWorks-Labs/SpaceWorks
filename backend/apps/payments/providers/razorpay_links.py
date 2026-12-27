"""One payable Razorpay link per charge, also when the answer to an earlier try was lost.

Razorpay takes a `reference_id` once. A try that was cut off may have made its link all the same, and then the next
try is refused although nobody here knows the link. So a refused reference is looked up: a link of this charge that
still fits is used, one that does not fit is cancelled first, and only then the next reference is tried.
Documented at razorpay.com/docs/api/payments/payment-links: create, fetch all (`?reference_id=`), cancel.
"""
import logging
from urllib.parse import urlencode

from apps.payments.providers.base import PaymentsUnavailable

logger = logging.getLogger(__name__)
MAX_REFERENCES = 5
CLOSED = {"cancelled", "expired"}
PAID = {"paid", "partially_paid"}


def open_link(provider, source, payload):
    """The link for `payload`: a new one, or the one an earlier try left behind."""
    first = payload["reference_id"]
    for number in range(1, MAX_REFERENCES + 1):
        # The same names in the same order at every try, so that no link of an earlier try is overlooked.
        reference = first if number == 1 else f"{first[:36]}-r{number}"
        try:
            return provider._request(source, "POST", "/payment_links", {**payload, "reference_id": reference})
        except PaymentsUnavailable as exc:
            if not getattr(exc, "is_duplicate_reference", False):
                raise
        link = _link_of_this_charge(provider, source, reference, payload)
        if link is None or link.get("status") in CLOSED:
            continue
        # Paid: money came in through the lost link. With its id on the charge the gateway poll can settle it.
        if link.get("status") in PAID or _fits(link, payload):
            return link
        if not provider.expire_checkout(source, link.get("id")):
            raise PaymentsUnavailable("An earlier Razorpay link could not be closed.")
    raise PaymentsUnavailable("Razorpay did not accept a payment link reference.")


def _link_of_this_charge(provider, source, reference, payload):
    """The link with this reference; None when it belongs to something else on the same Razorpay account."""
    answer = provider._request(source, "GET", f"/payment_links?{urlencode({'reference_id': reference})}")
    links = answer.get("payment_links")
    exact = [link for link in links if isinstance(link, dict) and link.get("reference_id") == reference] \
        if isinstance(links, list) else []
    if len(exact) != 1:  # still being made, or unclear: another reference now could mean two payable links
        logger.warning("razorpay_link_recovery_unclear", extra={"found": len(exact)})
        raise PaymentsUnavailable("Razorpay did not show the earlier payment link.")
    notes = exact[0].get("notes")
    ours = isinstance(notes, dict) and all(
        str(notes.get(key)) == payload["notes"].get(key) for key in ("payment_id", "makerspace_id"))
    return exact[0] if ours else None


def _fits(link, payload):
    return (link.get("status") == "created" and link.get("amount") == payload["amount"]
            and link.get("currency") == payload["currency"] and not link.get("amount_paid")
            and not link.get("accept_partial") and bool(link.get("short_url")))
