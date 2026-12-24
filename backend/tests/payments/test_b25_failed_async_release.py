"""backend-B25: a member checkout whose delayed payment failed can be paid again."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from apps.audit.models import AuditLog
from apps.payments import stripe_client
from apps.payments.checkout_expiry import release_failed_checkout, release_polled_failure
from apps.payments.models import Payment
from apps.payments.services_webhooks import apply_webhook_event
from apps.payments_rail import provider_poll

from tests.payments.test_stripe_webhook_order_mod3 import _paid_event, _setup


def _row(**values):
    return SimpleNamespace(**{"status": Payment.Status.PENDING, "Status": Payment.Status, "save": Mock(),
                              "stripe_checkout_session_id": "cs_1", "stripe_payment_intent_id": None, **values})


def test_releasing_forgets_the_page_once_and_keeps_the_intent():
    row = _row()
    release_failed_checkout(row, "cs_1", "pi_1")
    release_failed_checkout(row, "cs_1", "pi_1")
    assert (row.stripe_checkout_session_id, row.checkout_url, row.stripe_payment_intent_id) == (None, "", "pi_1")
    assert row.save.call_count == 1


def test_an_older_failure_leaves_the_newer_page_alone():
    row = _row(stripe_checkout_session_id="cs_2")
    release_failed_checkout(row, "cs_1", "pi_1")
    assert row.stripe_checkout_session_id == "cs_2" and row.save.call_count == 0


@pytest.mark.django_db
def test_a_late_success_of_the_released_page_still_settles():
    space, payment = _setup("b25-async")
    Payment.objects.filter(pk=payment.pk).update(stripe_checkout_session_id="cs_m3", checkout_url="https://pay.invalid")
    failed = {"id": "evt_b25_fail", "type": "checkout.session.async_payment_failed",
              "data": {"object": {"id": "cs_m3", "payment_intent": "pi_m3"}}}
    apply_webhook_event(space, failed)
    payment.refresh_from_db()
    assert payment.checkout_url == "" and payment.stripe_checkout_session_id is None
    assert apply_webhook_event(space, failed) is None
    late = _paid_event("evt_b25_late")
    late["type"] = "checkout.session.async_payment_succeeded"
    assert apply_webhook_event(space, late).status == Payment.Status.PAID_ONLINE


@pytest.mark.parametrize(("status", "failed_page", "paid"), [
    ("requires_payment_method", "cs_1", False), ("canceled", "cs_1", False), ("processing", "", False),
    ("requires_action", "", False), ("succeeded", "", True),
])
def test_the_poll_reads_the_intent_of_a_completed_unpaid_page(monkeypatch, status, failed_page, paid):
    client = Mock()
    client.v1.checkout.sessions.retrieve.return_value = {
        "status": "complete", "payment_status": "unpaid", "payment_intent": "pi_1"}
    monkeypatch.setattr(stripe_client, "build_client", lambda _source: client)
    monkeypatch.setattr(stripe_client, "retrieve_payment_intent",
                        lambda *_: {"status": status, "amount_received": 100, "currency": "usd"})
    row = SimpleNamespace(pk=1, provider="stripe", Provider=Payment.Provider,
                          stripe_checkout_session_id="cs_1", external_order_id="cs_1")
    result = provider_poll.poll_checkout(row, SimpleNamespace(provider="raw"))
    assert (result.failed_page, result.paid) == (failed_page, paid)


@pytest.mark.django_db
def test_the_poll_releases_once_and_the_later_webhooks_stay_quiet():
    space, payment = _setup("b25-poll")
    Payment.objects.filter(pk=payment.pk).update(stripe_checkout_session_id="cs_m3", checkout_url="https://pay.invalid")
    assert not release_polled_failure(payment.pk, "cs_old", "pi_m3")
    assert release_polled_failure(payment.pk, "cs_m3", "pi_m3")
    assert not release_polled_failure(payment.pk, "cs_m3", "pi_m3")
    for kind, obj in (("checkout.session.async_payment_failed", {"id": "cs_m3", "payment_intent": "pi_m3"}),
                      ("payment_intent.payment_failed", {"id": "pi_m3"})):
        apply_webhook_event(space, {"id": f"evt_{kind}", "type": kind, "data": {"object": obj}})
    failed = AuditLog.objects.filter(makerspace=space, action="payment.failed", target_id=str(payment.pk))
    assert failed.count() == 1
