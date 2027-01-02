"""backend-B25-r2 F4: the operator pages name the webhook events the code acts on."""
import inspect
import re
from pathlib import Path

import pytest

from apps.payments.providers.razorpay import PAID_EVENTS
from apps.payments.services_refund_webhooks import STRIPE_REFUND_EVENT_TYPES
from apps.payments.services_webhooks import STRIPE_DISPUTE_EVENT_TYPES, apply_webhook_event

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


@pytest.mark.parametrize("language, stripe_heading, razorpay_heading", [
    ("en", "### Stripe events", "### Razorpay events"), ("de", "### Stripe-Ereignisse", "### Razorpay-Ereignisse")])
def test_the_in_app_help_lists_every_event_the_code_acts_on(language, stripe_heading, razorpay_heading):
    """persona-fx-setup F3: a Space Manager sets the webhook up from the help, without the operator pages."""
    names = re.compile(r"[a-z_]+(?:\.[a-z_]+)+")
    text = (DOCS.parent / f"frontend/src/help-content/{language}/finance/charge-tracking-and-online-payments.md"
            ).read_text(encoding="utf-8")
    stripe, razorpay = (set(names.findall(text.split(heading)[1].split("\n#")[0])) for heading in (stripe_heading, razorpay_heading))
    handled = set(re.findall(r'"((?:checkout\.session|payment_intent|charge)\.[a-z_]+)"', inspect.getsource(apply_webhook_event)))
    assert stripe == handled | STRIPE_REFUND_EVENT_TYPES | STRIPE_DISPUTE_EVENT_TYPES
    table = next(line for line in (DOCS / "payment-billing.md").read_text(encoding="utf-8").splitlines()
                 if line.startswith("| A space's Razorpay webhook"))
    assert razorpay == set(names.findall(table)) and PAID_EVENTS | {"payment.failed"} <= razorpay
