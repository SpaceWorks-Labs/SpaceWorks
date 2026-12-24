"""backend-B25-r2 F4: the operator pages name the webhook events the code acts on."""
from pathlib import Path

import pytest

from apps.payments.services_refund_webhooks import STRIPE_REFUND_EVENT_TYPES
from apps.payments.services_webhooks import STRIPE_DISPUTE_EVENT_TYPES

DOCS = Path(__file__).resolve().parents[3] / "docs"
DELAYED = ("checkout.session.async_payment_succeeded", "checkout.session.async_payment_failed")
HOSTING = ("/api/v1/managed-hosting/webhooks/stripe", "/api/v1/managed-hosting/webhooks/razorpay")


@pytest.mark.parametrize("page", ["tutorials/take-payments.md", "hosting/managed-spaces.md", "upgrade-to-1.0.0.md"])
def test_an_operator_page_names_both_delayed_payment_events(page):
    text = (DOCS / page).read_text(encoding="utf-8")
    assert all(name in text for name in DELAYED)


def test_the_event_table_covers_the_code_and_the_hosting_addresses():
    text = (DOCS / "payment-billing.md").read_text(encoding="utf-8")
    assert all(f"`{name}`" in text for name in STRIPE_REFUND_EVENT_TYPES | STRIPE_DISPUTE_EVENT_TYPES)
    assert all(address in text for address in HOSTING)
