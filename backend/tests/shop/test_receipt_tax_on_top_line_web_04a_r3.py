"""line-web-04a-r3 F5: a receipt says whether the tax was included or added on top. Database-free: the order is a stand-in."""

from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

import pytest

from apps.shop import receipts


def _order(total, amount_due, tax_total):
    lines = SimpleNamespace(all=lambda: [])
    return SimpleNamespace(pk=1, makerspace=SimpleNamespace(name="Lab"), guest_name="", is_guest=False, pickup_code="K7",
                           channel="online", currency="inr", lines=lines, subtotal=Decimal(total),
                           discount_total=Decimal("0"), tax_total=Decimal(tax_total), total=Decimal(total),
                           amount_due=Decimal(amount_due), status="paid", paid_at=None)


@pytest.mark.parametrize("total, due, tax, inclusive", [
    ("100.00", "118.00", "18.00", False),  # added on top: amount_due is the gross
    ("118.00", "118.00", "18.00", True),   # included: amount_due equals the total
    ("100.00", "100.00", "0", False),      # no tax at all
])
def test_the_receipt_says_whether_tax_was_included(total, due, tax, inclusive):
    with mock.patch.object(receipts, "order_payment", return_value=None), \
            mock.patch.object(receipts, "feature_enabled", return_value=True):
        payload = receipts.receipt_payload(_order(total, due, tax))
    assert payload["tax_inclusive"] is inclusive
    assert payload["total"] == Decimal(due)
