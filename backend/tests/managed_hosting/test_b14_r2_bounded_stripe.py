"""B14 r2 F10: every hosting Stripe call uses the bounded client, and a create names its attempt."""
from pathlib import Path
from types import SimpleNamespace

from apps.managed_hosting import online, online_lookup

APP = Path(online.__file__).resolve().parent


def test_every_hosting_call_goes_through_new_client(monkeypatch):
    calls, keys = [], []

    def record(name, result):
        def call(*args, **kwargs):
            calls.append((name, args, kwargs))
            return result
        return call

    client = SimpleNamespace(v1=SimpleNamespace(
        checkout=SimpleNamespace(sessions=SimpleNamespace(
            create=record("create", {"id": "cs_1", "url": "https://pay.test/cs_1"}),
            retrieve=record("retrieve", {"status": "complete", "payment_status": "unpaid",
                                         "payment_intent": "pi_1"}),
            expire=record("expire", {}))),
        payment_intents=SimpleNamespace(retrieve=record("intent", {"status": "processing"})),
    ))
    monkeypatch.setattr(online_lookup, "stripe_client",
                        SimpleNamespace(new_client=lambda key: keys.append(key) or client))
    row = SimpleNamespace(secret=lambda name: "sk_test_hosting")
    invoice = SimpleNamespace(pk=3, number="INV-3", currency="INR", amount_minor=500, checkout_marker="pending:1.000")

    assert online._stripe_session(row, invoice, "https://app.test/back?x=1") == ("cs_1", "https://pay.test/cs_1")
    assert online_lookup._stripe_page(row, "cs_1", invoice).state == online_lookup.PENDING
    assert online._stripe_close(row, "cs_1") is True

    assert [name for name, *_ in calls] == ["create", "retrieve", "intent", "expire"]
    assert set(keys) == {"sk_test_hosting"}
    assert calls[0][2]["options"] == {"idempotency_key": "hosting-invoice-3-pending:1.000"}
    assert calls[0][2]["params"]["line_items"][0]["price_data"]["unit_amount"] == 500


def test_no_hosting_module_calls_the_sdks_global_resources():
    for path in APP.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert "stripe.checkout" not in text and "stripe.PaymentIntent" not in text, path.name
