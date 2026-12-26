"""Refunding a payment that arrived for a closed hosting invoice (backend-B25-r3 F3), by invoice state."""
from datetime import date
from unittest.mock import Mock

import pytest

from apps.audit import services as audit
from apps.managed_hosting import billing, extra_payments

from .helpers import api, space, superadmin

pytestmark = pytest.mark.django_db
URL = "/api/v1/admin/platform/hosting-invoices/{}/refund-extra-payment"


def _invoice(root, lab):
    return billing.create_invoice(root, {"makerspace_id": lab.pk, "amount_minor": 5000, "currency": "usd",
                                         "description": "Hosting", "due_on": date.today()})


def _arrived(invoice, reference):
    audit.record(None, "managed_hosting.invoice_payment_mismatch", makerspace=invoice.makerspace, target=invoice,
                 meta={"method": "online_stripe", "reference": reference, "reason": f"invoice_{invoice.status}",
                       "paid_amount_minor": 5000, "paid_currency": "USD"})


def test_only_a_payment_for_a_closed_invoice_can_be_refunded_once(plans_on, monkeypatch):
    send = Mock(return_value="done")
    monkeypatch.setattr(extra_payments, "_send", send)
    lab, root = space("fm-extra"), superadmin("fm-extra-root")
    client, body = api(root), {"reference": "pi_extra"}
    open_one = _invoice(root, lab)
    assert client.post(URL.format(open_one.pk), body, format="json").status_code == 404  # nothing arrived
    paid = _invoice(root, lab)
    billing.record_payment(root, paid.pk, method="cash", reference="R1", received_on=date.today())
    voided = _invoice(root, lab)
    billing.void(root, voided.pk, "issued twice")
    for invoice in (paid, voided):
        invoice.refresh_from_db()
        _arrived(invoice, "pi_extra")
        made = client.post(URL.format(invoice.pk), body, format="json")
        assert made.status_code == 200, made.content
        assert made.json()["extra_payments"][0]["refunded"] is True
        assert client.post(URL.format(invoice.pk), body, format="json").status_code == 409
    assert send.call_count == 2
