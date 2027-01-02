"""A checkout asked for before the update and again after it opens no second payable page (decision 2464)."""
from types import SimpleNamespace
from unittest import mock

import pytest
import stripe

from apps.payments import stripe_client
from apps.payments.resolution import PaymentSource


class Provider:
    """Stripe's idempotency rule: a key returns what it made; other parameters under it are refused."""

    def __init__(self):
        self.keys, self.calls = {}, []
        sessions = SimpleNamespace(create=self.create)
        self.client = SimpleNamespace(v1=SimpleNamespace(checkout=SimpleNamespace(sessions=sessions)))

    def create(self, *, params, options):
        self.calls.append(params)
        key = options["idempotency_key"]
        held = self.keys.setdefault(key, (params, f"cs_{len(self.keys) + 1}"))
        if held[0] != params:
            raise stripe.IdempotencyError("Keys for idempotent requests can only be used with the same parameters.")
        return {"id": held[1]}


@pytest.mark.parametrize("fee", [None, 25])
def test_the_page_made_before_the_update_comes_back(fee):
    provider, source = Provider(), PaymentSource("raw", "sk_test", "whsec")
    old = {"mode": "payment", "metadata": {"payment_id": "7"}}
    if fee:
        old["payment_intent_data"] = {"application_fee_amount": fee}
    new = {**old, "payment_intent_data": {**old.get("payment_intent_data", {}), "metadata": {"payment_id": "7"}}}

    def ask(params):
        return stripe_client.create_checkout_session(source, idempotency_key="payment-checkout-7-0", **params)

    with mock.patch.object(stripe_client, "build_client", return_value=provider.client):
        first = ask(old)  # its answer is lost
        again = ask(new)
    assert again == first and len(provider.keys) == 1
    assert provider.calls == [old, new, old]


def test_a_refusal_that_the_update_did_not_cause_stays_a_refusal():
    provider, source = Provider(), PaymentSource("raw", "sk_test", "whsec")
    with mock.patch.object(stripe_client, "build_client", return_value=provider.client):
        stripe_client.create_checkout_session(source, idempotency_key="k", mode="payment", success_url="a")
        with pytest.raises(stripe.IdempotencyError):
            stripe_client.create_checkout_session(
                source, idempotency_key="k", mode="payment", success_url="b",
                payment_intent_data={"metadata": {"payment_id": "7"}})
    assert len(provider.keys) == 1
