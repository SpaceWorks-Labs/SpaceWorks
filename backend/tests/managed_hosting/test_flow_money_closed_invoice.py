"""FLOW-MONEY: a provider capture for an invoice that is no longer open is flagged, never dropped."""
import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.managed_hosting import online
from apps.managed_hosting.models import HostingInvoice, HostingInvoiceReceipt
from tests.return_helpers import make_space

pytestmark = [pytest.mark.django_db, pytest.mark.area_platform]


def _invoice(slug, status):
    space = make_space(slug)
    return HostingInvoice.objects.create(
        number=f"FM-{slug}", makerspace=space, makerspace_id_snapshot=space.pk, makerspace_name=space.name,
        description="Hosting", amount_minor=100, currency="INR", due_on=timezone.localdate(), status=status,
        **({"voided_at": timezone.now(), "void_reason": "mistake"} if status == HostingInvoice.Status.VOID else {}))


def _event(invoice, reference):
    return {"invoice_id": str(invoice.pk), "amount_minor": 100, "currency": "INR", "reference": reference,
            "method": HostingInvoiceReceipt.Method.ONLINE_STRIPE}


def _flags(invoice):
    return AuditLog.objects.filter(action="managed_hosting.invoice_payment_mismatch", target_id=str(invoice.pk))


def test_a_capture_for_a_voided_invoice_is_flagged_once_and_the_invoice_stays_void():
    invoice = _invoice("fm-void", HostingInvoice.Status.VOID)
    assert online.settle(_event(invoice, "pi_1")) is False
    assert online.settle(_event(invoice, "pi_1")) is False
    invoice.refresh_from_db()
    assert invoice.status == HostingInvoice.Status.VOID and not invoice.receipts.exists()
    rows = _flags(invoice)
    assert rows.count() == 1 and rows.get().meta["reason"] == "invoice_void"


def test_a_second_capture_after_settlement_is_flagged_but_a_retry_of_the_first_is_not():
    invoice = _invoice("fm-paid", HostingInvoice.Status.OPEN)
    assert online.settle(_event(invoice, "pi_first")) is True
    assert online.settle(_event(invoice, "pi_first")) is False  # webhook retry: quiet
    assert not _flags(invoice).exists()
    assert online.settle(_event(invoice, "pi_second")) is False  # a different payment: money to reconcile
    assert _flags(invoice).count() == 1
    assert invoice.receipts.count() == 1
