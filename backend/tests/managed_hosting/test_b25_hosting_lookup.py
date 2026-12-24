"""backend-B25-r2 F1 (decision 2274): a hosting payment is found without its webhook."""
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import requests
import stripe
from django.utils import timezone

from apps.managed_hosting import billing, online, online_lookup
from apps.managed_hosting.models import HostingInvoice, PlatformHostingBillingSettings
from apps.managed_hosting.tasks import sweep

from tests.managed_hosting.test_checkout_idempotent_845 import sdk_session, world  # noqa: F401

INVOICE = SimpleNamespace(pk=5, amount_minor=100, currency="INR")
PAID = {"status": "complete", "payment_status": "paid", "amount_total": 100, "currency": "inr",
        "payment_intent": "pi_1", "url": None}


def _settings(**values):
    return SimpleNamespace(secret=lambda _name: "k", razorpay_key_id="rzp", **values)


def test_a_paid_session_gives_the_event_the_webhook_would(monkeypatch):
    monkeypatch.setattr(stripe.checkout.Session, "retrieve", Mock(return_value=sdk_session(PAID)))
    page = online_lookup.read_page(_settings(), "stripe", "cs_1", INVOICE)
    assert page.state == "paid" and page.event.session_id == "cs_1"
    assert page.event == {"invoice_id": "5", "amount_minor": 100, "currency": "INR", "reference": "pi_1",
                          "method": "online_stripe"}


def test_a_paid_link_gives_the_payment_id(monkeypatch):
    body = {"status": "paid", "currency": "INR",
            "payments": [{"payment_id": "pay_1", "amount": 100, "status": "captured"}]}
    monkeypatch.setattr(requests, "get", Mock(return_value=Mock(json=lambda: body)))
    page = online_lookup.read_page(_settings(), "razorpay", "plink_1", INVOICE)
    assert (page.state, page.event["reference"], page.event["amount_minor"]) == ("paid", "pay_1", 100)


@pytest.mark.parametrize("provider", ["stripe", "razorpay"])
def test_no_page_opens_without_a_webhook_secret(monkeypatch, provider):
    row = PlatformHostingBillingSettings(provider=provider, stripe_secret_key="sk", razorpay_key_id="id",
                                         razorpay_key_secret="s")
    monkeypatch.setattr(online, "require_online_billing", lambda: None)
    monkeypatch.setattr(PlatformHostingBillingSettings, "load", lambda: row)
    claim = Mock()
    monkeypatch.setattr(online, "_claim", claim)
    with pytest.raises(online.ProviderUnavailable):
        online.start_checkout(1, 1)
    assert claim.call_count == 0


@pytest.mark.django_db(transaction=True)
def test_the_sweep_settles_once_and_the_webhook_after_it_is_quiet(world, monkeypatch):
    space, invoice, _, retrieve = world
    online.start_checkout(space.pk, invoice.pk)
    retrieve.return_value = sdk_session(PAID)
    sweep()
    sweep()
    row = HostingInvoice.objects.get(pk=invoice.pk)
    assert row.status == HostingInvoice.Status.PAID and row.receipts.count() == 1
    online.settle(online_lookup.read_page(PlatformHostingBillingSettings.load(), "stripe", "cs_1", row).event)
    assert row.receipts.count() == 1


@pytest.mark.django_db
@pytest.mark.parametrize(("answer", "enforced"), [
    (sdk_session(PAID), 0), (RuntimeError("down"), 0),
    (sdk_session({**PAID, "payment_status": "unpaid"}), 0),
    (sdk_session({"status": "expired", "url": None}), 1),
])
def test_a_space_is_not_made_read_only_while_the_result_is_unknown(world, answer, enforced):
    space, invoice, _, retrieve = world
    cfg = PlatformHostingBillingSettings.load()
    cfg.auto_enforce_enabled = True
    cfg.save()
    online.start_checkout(space.pk, invoice.pk)
    retrieve.side_effect = [answer]
    later = invoice.due_on + timedelta(days=cfg.grace_days + 1)
    assert later > timezone.localdate()
    assert billing.enforce_overdue(later) == enforced


@pytest.mark.parametrize(("intent_status", "state"), [
    ("requires_payment_method", "failed"), ("canceled", "failed"), ("processing", "pending"),
    ("requires_action", "pending"), ("succeeded", "paid"),
])
def test_a_completed_unpaid_session_is_read_from_its_intent(monkeypatch, intent_status, state):
    session = sdk_session({**PAID, "payment_status": "unpaid"})
    monkeypatch.setattr(stripe.checkout.Session, "retrieve", Mock(return_value=session))
    intent = stripe.PaymentIntent.construct_from({"id": "pi_1", "status": intent_status}, "sk_test_unused")
    monkeypatch.setattr(stripe.PaymentIntent, "retrieve", Mock(return_value=intent))
    assert online_lookup.read_page(_settings(), "stripe", "cs_1", INVOICE).state == state


@pytest.mark.django_db
def test_a_failed_debit_found_by_the_sweep_releases_the_page(world, monkeypatch):
    space, invoice, create, retrieve = world
    online.start_checkout(space.pk, invoice.pk)
    retrieve.return_value = sdk_session({**PAID, "payment_status": "unpaid"})
    intent = stripe.PaymentIntent.construct_from({"status": "requires_payment_method"}, "sk_test_unused")
    monkeypatch.setattr(stripe.PaymentIntent, "retrieve", Mock(return_value=intent))
    sweep()
    assert HostingInvoice.objects.get(pk=invoice.pk).provider_session_id == ""
    create.return_value = {"id": "cs_2", "url": "https://pay.invalid/2"}
    assert online.start_checkout(space.pk, invoice.pk) == "https://pay.invalid/2"


def test_every_razorpay_page_has_its_own_reference(monkeypatch):
    post = Mock()
    post.return_value.json.return_value = {"id": "plink_1", "short_url": "https://pay.invalid"}
    monkeypatch.setattr(online.requests, "post", post)
    for marker in ("pending:1766000000.001", "pending:1766000900.002"):
        invoice = SimpleNamespace(pk=5, number="H" * 24, amount_minor=100, currency="INR", checkout_marker=marker)
        online._razorpay_link(_settings(razorpay_key_secret="s"), invoice, "https://back.invalid")
    first, second = (call.kwargs["json"] for call in post.call_args_list)
    assert first["reference_id"] != second["reference_id"] and len(first["reference_id"]) <= 40
    assert first["notes"] == second["notes"] == {"hosting_invoice_id": "5"}


@pytest.mark.parametrize(("state", "released"), [("dead", True), ("open", False), ("pending", False)])
def test_only_a_dead_page_is_forgotten(monkeypatch, state, released):
    monkeypatch.setattr(online_lookup, "read_page", lambda *_: online_lookup.Page(state))
    release = Mock()
    monkeypatch.setattr(online_lookup, "release_failed_checkout", release)
    online_lookup._apply_page(None, SimpleNamespace(pk=5, provider="razorpay"), "plink_1", set())
    assert release.call_args_list == ([((5, "plink_1", "razorpay"),)] if released else [])
