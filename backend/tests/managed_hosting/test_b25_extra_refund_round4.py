"""Round 4 of the hosting refunds (K1 to K5). No database, no network."""
from datetime import timedelta
from types import SimpleNamespace as NS
from unittest.mock import MagicMock, Mock

import pytest
from django.utils import timezone

from apps.managed_hosting import billing_notices, billing_wording, extra_payments, mismatch_notice, purge_hold
from apps.space_controls import health

SPACE = NS(pk=7)
FLAG = NS(target_id="1", meta={"reference": "pay_9", "paid_amount_minor": 5000, "paid_currency": "INR"})


@pytest.fixture
def open_invoice(monkeypatch):
    """An open invoice of 90.00 with a payment of 50.00 flagged on it."""
    invoices = MagicMock()
    invoices.objects.filter.return_value.order_by.return_value = [
        NS(pk=1, number="H-1", amount_minor=9000, currency="INR", status="open")]
    receipts, logs = MagicMock(), MagicMock()
    receipts.objects.filter.return_value.values_list.return_value = []
    logs.objects.filter.return_value.order_by.return_value = [FLAG]
    monkeypatch.setattr(purge_hold, "HostingInvoice", invoices)
    monkeypatch.setattr(purge_hold, "HostingInvoiceReceipt", receipts)
    monkeypatch.setattr(purge_hold, "AuditLog", logs)
    monkeypatch.setattr(purge_hold, "extra_payments_for", lambda rows: {1: []})
    monkeypatch.setattr(purge_hold, "plans_enabled", lambda: True)
    return NS(receipts=receipts)


def test_a_wrong_amount_on_an_open_invoice_holds_the_deletion(open_invoice):
    rows = purge_hold.owed(SPACE)
    assert [(row["reference"], row["amount_minor"], row["invoice_open"]) for row in rows] == [("pay_9", 5000, True)]
    text = " ".join(purge_hold.hold_lines(SPACE))
    assert "still open" in text and "void the invoice first" in text


def test_a_recorded_payment_is_not_extra_money(open_invoice):
    open_invoice.receipts.objects.filter.return_value.values_list.return_value = [(1, "pay_9")]
    assert purge_hold.owed(SPACE) == []


def _told(monkeypatch, row):
    invoices = MagicMock()
    monkeypatch.setattr(purge_hold, "HostingInvoice", invoices)
    monkeypatch.setattr(purge_hold, "owed", lambda space: [row])
    slots = []
    monkeypatch.setattr(extra_payments, "_tell", lambda invoice, slot: slots.append(slot))
    purge_hold.tell_operator_once(SPACE)
    return slots[0]


ROW = {"number": "H-1", "reference": "pay_9", "refunded": False, "invoice_open": False, "certain_on": None}


@pytest.mark.parametrize(("change", "slot"), [
    ({}, "refund-held:pay_9"),
    ({"invoice_open": True}, "refund-held-open:pay_9"),
    ({"refunded": True, "certain_on": "2027-02-15"}, "refund-held-wait:2027-02-15:pay_9"),
])
def test_the_waiting_mail_is_chosen_by_the_next_step(monkeypatch, change, slot):
    assert _told(monkeypatch, {**ROW, **change}) == slot


def test_a_waiting_deletion_reaches_the_operator_for_an_open_invoice():
    invoice = NS(status="open", makerspace_id=None)
    assert billing_notices._live(invoice, "refund_failed", "refund-held-open")
    assert not billing_notices._live(invoice, "refund_failed", "refund-reversed")


def test_with_hosting_off_no_waiting_mail_says_refund_it():
    for marker in ("refund-held", "refund-held-open"):
        assert "provider's dashboard" in str(billing_wording.WHEN_OFF[marker])
    assert "{date}" in str(billing_wording.WHEN_OFF["refund-held-wait"])


def test_a_refunded_payment_says_to_wait_until_its_date(open_invoice, monkeypatch):
    made = timezone.now() - timedelta(days=1)
    item = {"reference": "pay_1", "amount_minor": 5000, "currency": "INR", "refunded": True, "refunded_at": made}
    monkeypatch.setattr(purge_hold, "extra_payments_for", lambda rows: {1: [item]})
    open_invoice.receipts.objects.filter.return_value.values_list.return_value = [(1, "pay_9")]
    text = " ".join(purge_hold.hold_lines(SPACE))
    assert "Wait until " + (made + timedelta(days=45)).date().isoformat() in text and "Refund it" not in text


def test_a_currency_outside_the_list_is_written_in_minor_units():
    line = purge_hold._line({"number": "H-1", "reference": "r", "currency": "ISK", "amount_minor": 700,
                             "refunded": False, "invoice_open": False})
    assert "700 minor units ISK" in line
    assert billing_notices.amount_text(5000, "INR") == "50.00"


@pytest.mark.parametrize(("item", "returned"), [
    ({"refunded": False}, 0),
    ({"refunded": False, "returned_minor": 2000}, 2000),
    ({"refunded": True, "refunded_at": timezone.now()}, 5000),
])
def test_the_audit_row_says_what_the_app_had_refunded(open_invoice, monkeypatch, item, returned):
    item = {"reference": "pay_1", "amount_minor": 5000, "currency": "INR", **item}
    monkeypatch.setattr(purge_hold, "extra_payments_for", lambda rows: {1: [item]})
    open_invoice.receipts.objects.filter.return_value.values_list.return_value = [(1, "pay_9")]
    record = Mock()
    monkeypatch.setattr(purge_hold, "audit", NS(record=record))
    purge_hold.require_returned(SPACE, "root", True)
    meta = record.call_args.kwargs["meta"]
    assert (meta["refunded"], meta["returned_minor"]) == (item["refunded"], returned)


def test_money_after_the_deletion_is_mailed_to_the_operators(monkeypatch):
    sent = []
    monkeypatch.setattr(billing_notices, "notify", lambda invoice, kind, slot=None: sent.append((kind, slot)))
    mismatch_notice.notify_superadmins(NS(pk=1, makerspace_id=None, makerspace_id_snapshot=7), "pay_2")
    assert sent == [("refund_failed", "after-delete:pay_2")]


def test_the_space_card_says_why_a_due_purge_waits(monkeypatch):
    monkeypatch.setattr(purge_hold, "hold_lines", lambda space: ["why"])
    now = timezone.now()
    assert health._waiting_for(SPACE, NS(purge_due_at=now - timedelta(days=1))) == ["why"]
    assert health._waiting_for(SPACE, NS(purge_due_at=now + timedelta(days=1))) == []
