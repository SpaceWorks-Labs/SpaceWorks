"""backend-B25: provider answers are read from real SDK objects, which have no dict methods."""
import pytest
import stripe

from apps.payments.method_labels import stripe_label

VISA = {"object": "charge", "payment_method_details": {"type": "card", "card": {"brand": "visa", "last4": "4242"}}}
KEY = "sk_test_unused"


@pytest.mark.parametrize("answer", [
    stripe.Charge.construct_from(VISA, KEY),
    stripe.PaymentIntent.construct_from({"object": "payment_intent", "latest_charge": VISA}, KEY),
    stripe.StripeObject.construct_from({"charges": {"object": "list", "data": [VISA]}}, KEY),
])
def test_a_stripe_payment_gets_its_method_label(answer):
    assert stripe_label(answer) == "Visa \u2022\u20224242"

