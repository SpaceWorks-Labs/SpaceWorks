"""The "payable until" rules on the real functions, without a database (decision 2333)."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from apps.makerspaces import membership_admission_payments as admission
from apps.makerspaces import membership_plan_promise as promise
from apps.payments import checkout_coordination, checkout_subject, debits, gateway_poll, resolution, stripe_client
from apps.payments.models import Payment
from apps.payments_rail import provider_poll

RAISED = datetime(2027, 1, 1, 12, tzinfo=timezone.utc)
END = datetime(2027, 1, 16, tzinfo=timezone.utc)  # end of the 14th day after


@pytest.fixture(autouse=True)
def _no_offline_decision_open(monkeypatch):
    monkeypatch.setattr(checkout_coordination, "settlement_in_progress", lambda _payment: False)


def _payment(**values):
    return SimpleNamespace(**{"created_at": RAISED, "due_at": None, "status": Payment.Status.PENDING,
                              "makerspace": SimpleNamespace(timezone="UTC"),
                              "subject_type": Payment.SubjectType.MEMBERSHIP_REQUEST, **values})


def _row(mode="", expires=END):
    return SimpleNamespace(selected_plan_id=1, selected_plan=SimpleNamespace(join_mode=mode), expires_at=expires,
                           save=Mock())


@pytest.mark.parametrize(("mode", "expires", "until"), [
    ("closed", END + timedelta(days=9), END), ("", END + timedelta(days=9), END + timedelta(days=9)),
    ("", END - timedelta(days=9), END), ("", None, END),
])
def test_there_is_one_payable_until(mode, expires, until):
    assert promise.payable_until(_row(mode, expires), _payment()) == until


@pytest.mark.parametrize(("after", "kept"), [
    (timedelta(seconds=-1), True), (timedelta(0), True), (timedelta(days=6, hours=23), True),
    (timedelta(days=7), False),
])
def test_an_unpaid_application_waits_a_week_page_or_not(monkeypatch, after, kept):
    monkeypatch.setattr(debits, "pending", lambda _payment: False)
    assert admission._keep_for_payer(_row(), _payment(), END + after) is kept


def test_a_claim_or_proposal_staff_have_not_decided_keeps_the_application_until_they_do(monkeypatch):
    monkeypatch.setattr(debits, "pending", lambda _payment: False)
    later = END + timedelta(days=90)
    monkeypatch.setattr(checkout_coordination, "settlement_in_progress", lambda _payment: True)
    assert admission._keep_for_payer(_row(), _payment(), later)
    monkeypatch.setattr(checkout_coordination, "settlement_in_progress", lambda _payment: False)  # rejected
    assert not admission._keep_for_payer(_row(), _payment(), later)


def test_a_running_debit_is_kept_and_refuses_a_second_payment(monkeypatch):
    monkeypatch.setattr(debits, "pending", lambda _payment: True)
    assert admission._keep_for_payer(_row(), _payment(), END + timedelta(days=90))
    for refuse in (checkout_subject.require_payable_subject, checkout_subject.require_recordable_subject):
        with pytest.raises(checkout_subject.PaymentDebitPending):
            refuse(_payment())


@pytest.mark.parametrize(("charge", "paid_at"), [({"created": 1_900_000_000}, 1_900_000_000), ("ch_1", 0)])
def test_the_polls_payment_time_is_the_charges_never_the_pages(monkeypatch, charge, paid_at):
    client = Mock()
    client.v1.checkout.sessions.retrieve.return_value = {
        "payment_status": "paid", "payment_intent": "pi_1", "amount_total": 100, "currency": "usd",
        "created": 1_800_000_000}
    monkeypatch.setattr(stripe_client, "build_client", lambda _source: client)
    monkeypatch.setattr(stripe_client, "retrieve_payment_intent",
                        lambda *_: {"latest_charge": charge, "created": 1_800_000_000})
    row = SimpleNamespace(pk=1, provider="stripe", Provider=Payment.Provider,
                          stripe_checkout_session_id="cs_1", external_order_id="cs_1")
    assert provider_poll.poll_checkout(row, SimpleNamespace(provider="raw")).paid_at == paid_at


def test_the_poll_ends_a_debit_whose_failure_webhook_was_lost(monkeypatch):
    monkeypatch.setattr(stripe_client, "retrieve_payment_intent", lambda *_: {"status": "requires_payment_method"})
    monkeypatch.setattr(resolution, "source_for_payment", lambda _payment: SimpleNamespace(provider="raw"))
    monkeypatch.setattr(gateway_poll, "_opened_at", lambda _payment: RAISED)
    note = Mock()
    monkeypatch.setattr(debits, "note_failed", note)
    row = SimpleNamespace(pk=1, makerspace_id=2, status=Payment.Status.PENDING, provider="stripe",
                          Provider=Payment.Provider, stripe_checkout_session_id=None, external_order_id=None,
                          stripe_payment_intent_id="pi_1")
    gateway_poll._poll_attempt(row, RAISED)
    note.assert_called_once_with(1, 2, "pi_1")
