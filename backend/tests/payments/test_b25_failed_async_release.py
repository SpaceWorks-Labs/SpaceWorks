"""backend-B25: a member checkout whose delayed payment failed can be paid again."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from apps.audit.models import AuditLog
from apps.payments import failure_notifications, services_webhooks, stripe_client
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


ASYNC, INTENT = "checkout.session.async_payment_failed", "payment_intent.payment_failed"


def _failure(kind, method="sepa_debit", suffix=""):
    obj = {"id": "cs_m3", "payment_intent": "pi_m3"} if kind == ASYNC else {
        "id": "pi_m3", "last_payment_error": {"payment_method": {"type": method}}}
    return {"id": f"evt_{kind}{suffix}", "type": kind, "data": {"object": obj}}


def _notices(monkeypatch):
    """The real record_payment_failure over an in-memory audit table; returns the notices sent."""
    rows, sent = [], []

    class Told(list):
        def exists(self):
            return bool(self)

        def filter(self, **wanted):
            def matches(meta):
                return all(wanted_value in meta if key == "meta__has_key" else meta.get(key[6:]) == wanted_value
                           for key, wanted_value in wanted.items())
            return Told(meta for meta in self if matches(meta))

    def record(*_, meta, **__):
        rows.append(meta)
        return SimpleNamespace(pk=len(rows))

    monkeypatch.setattr(failure_notifications, "AuditLog", SimpleNamespace(
        objects=SimpleNamespace(filter=lambda **_: Told(rows))))
    monkeypatch.setattr(failure_notifications, "audit", SimpleNamespace(record=record))
    monkeypatch.setattr(failure_notifications, "notify_payment", lambda *_, **__: sent.append(1))
    return sent


def _report(source):
    row = SimpleNamespace(pk=1, makerspace_id=1, makerspace=None, status=Payment.Status.PENDING,
                          Status=Payment.Status)
    page = "" if source in (INTENT, "card") else "cs_m3"
    debit = "" if source == "card" else "pi_m3"
    failure_notifications.record_payment_failure(row, event_id=source, provider="stripe", page=page,
                                                 debit_intent=debit)


@pytest.mark.parametrize("order", [
    (ASYNC, INTENT, ASYNC, INTENT), (INTENT, ASYNC), ("poll", ASYNC, INTENT),
    (INTENT, "poll", ASYNC), (ASYNC, "poll", INTENT),
])
def test_one_failed_debit_gives_one_notice_in_any_order(monkeypatch, order):
    sent = _notices(monkeypatch)
    for source in order:
        _report(source)
    assert len(sent) == 1


def test_a_card_decline_does_not_swallow_the_later_failed_debit(monkeypatch):
    sent = _notices(monkeypatch)
    for source in ("card", ASYNC, INTENT):
        _report(source)
    assert len(sent) == 2


@pytest.mark.parametrize(("method", "delayed"), [("sepa_debit", True), ("card", False), (None, True)])
def test_an_intent_failure_names_its_kind(method, delayed):
    error = {"payment_method": {"type": method}} if method else {}
    assert services_webhooks._delayed_debit({"last_payment_error": error}) is delayed


@pytest.mark.django_db
@pytest.mark.parametrize("order", [(ASYNC, INTENT), (INTENT, ASYNC)])
def test_both_webhooks_of_one_debit_tell_the_payer_once(order):
    space, payment = _setup("b25-both")
    Payment.objects.filter(pk=payment.pk).update(
        stripe_checkout_session_id="cs_m3", stripe_payment_intent_id="pi_m3", checkout_url="https://pay.invalid")
    for kind in (*order, order[0]):
        apply_webhook_event(space, _failure(kind))
    assert AuditLog.objects.filter(action="payment.failed", target_id=str(payment.pk)).count() == 1


@pytest.mark.django_db
def test_the_poll_releases_once_and_the_later_webhooks_stay_quiet():
    space, payment = _setup("b25-poll")
    Payment.objects.filter(pk=payment.pk).update(stripe_checkout_session_id="cs_m3", checkout_url="https://pay.invalid")
    assert not release_polled_failure(payment.pk, "cs_old", "pi_m3")
    assert release_polled_failure(payment.pk, "cs_m3", "pi_m3")
    assert not release_polled_failure(payment.pk, "cs_m3", "pi_m3")
    for kind in (ASYNC, INTENT):
        apply_webhook_event(space, _failure(kind))
    failed = AuditLog.objects.filter(makerspace=space, action="payment.failed", target_id=str(payment.pk))
    assert failed.count() == 1


def test_two_declined_cards_on_one_app_payment_give_two_notices(monkeypatch):
    sent = _notices(monkeypatch)
    _report("card")
    _report("card")
    assert len(sent) == 2
