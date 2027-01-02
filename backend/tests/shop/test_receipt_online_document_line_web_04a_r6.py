"""line-web-04a-r6 F1: an online receipt's document stores the provider (``stripe``) as its settlement method; the
receipt still says "online". A desk receipt keeps the document's method. Database-free stand-ins."""

from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

from apps.shop import receipts


def _order():
    return SimpleNamespace(pk=1, makerspace=SimpleNamespace(name="Lab", timezone="Asia/Kolkata"), guest_name="", is_guest=False,
                           pickup_code="K7", channel="online", currency="inr", lines=SimpleNamespace(all=lambda: []),
                           subtotal=Decimal("500"), discount_total=Decimal("0"), tax_total=Decimal("0"), total=Decimal("500"),
                           amount_due=Decimal("500"), status="paid", paid_at=None)


def _payload(payment, document):
    with mock.patch.object(receipts, "order_payment", return_value=payment), \
            mock.patch.object(receipts, "_document", return_value=document), \
            mock.patch.object(receipts, "feature_enabled", return_value=False):
        return receipts.receipt_payload(_order())


def _document(method):
    return SimpleNamespace(settlement_method=method, tax_breakdown={}, number="R-1", issued_at=None)


def test_an_online_payment_reads_online_whatever_the_document_holds():
    assert _payload(SimpleNamespace(status="paid_online", provider="stripe"), _document("stripe"))["method"] == "online"


def test_a_desk_payment_keeps_the_documents_method():
    assert _payload(SimpleNamespace(status="paid_offline"), _document("bank_transfer"))["method"] == "bank_transfer"


def test_a_waived_charge_has_no_method_even_with_a_document():
    assert _payload(SimpleNamespace(status="waived", provider="unclaimed"), _document("unclaimed"))["method"] == ""
