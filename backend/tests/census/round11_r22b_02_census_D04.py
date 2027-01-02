"""Round 22B shard 02 (decisions 627, 760): finance documents in a report window.

``PaymentDocument`` is the accounting row every tax / journal report reads. Two clocks, two contracts:

* ``issued_at``  the tax reports (GSTR-3B, tax summary, documents register): the document counts in ``[start, end)``
* ``money_at``   the accounting journal, receipts-and-payments and money-methods reports: the date the money moved, ``[start, end)``
  (receipts-and-payments also carries earlier money of the same financial year in the opening balance, so only ``end`` excludes there)

A fresh payment (and its document) is built per probe, so the only thing that differs between probes is the instant.
"""
from datetime import date
from decimal import Decimal
from itertools import count
from unittest import mock

from django.utils import timezone

from tests.census.round11_op_world_census_D04 import pending_charge
from tests.census.round11_r22b_world_census_D04 import HALF_OPEN, fill, window_case
from tests.census.scenarios_census_D04 import key

_SEQUENCE = count(1)
GST = {"mode": "gst_india", "supply_type": "intra", "tax_name": "GST", "rate_bps": 1800,
       "figures": {"taxable": "10.00", "tax": "1.80", "gross": "11.80",
                   "components": [{"code": "cgst", "amount": "0.90"}, {"code": "sgst", "amount": "0.90"}]}}


def document(tenant, at, *, issued, breakdown=None):
    from apps.payments.models import PaymentDocument
    from apps.payments.models import Payment
    payment = pending_charge(tenant.world)
    Payment.objects.filter(pk=payment.pk).update(status="paid_online")  # a receipt documents a COLLECTED payment
    payment.refresh_from_db()
    number = next(_SEQUENCE)
    extra = {"fy_start": date(2024, 4, 1), "number_series": "receipt", "tax_breakdown": breakdown} if breakdown else {}
    lines = [{"label": "Census", "quantity": "1", "unit_amount": "5.000", "total": "5.000"}]
    # issued_at is auto_now_add and a document is append-only (no UPDATE), so the insert itself runs at the probe instant
    with mock.patch("django.utils.timezone.now", return_value=at if issued else timezone.now()):
        row = fill(PaymentDocument, tenant.ctx, makerspace=tenant.space, payment=payment, sequence=number, number=f"R22B-{tenant.space.pk}-{number}",
                   kind="receipt", amount=Decimal("5.000"), currency="usd", money_at=at, settlement_method="cash", issuer={"name": "Census"},
                   payer_label="Census payer", payer_type="member", lines=lines, **extra)
    return row


def issued(tenant, at, i):
    return document(tenant, at, issued=True)


def issued_with_tax(tenant, at, i):
    return document(tenant, at, issued=True, breakdown=GST)


def money_moved(tenant, at, i):
    return document(tenant, at, issued=False)


def by_range(invoke, tenant, window):
    return invoke(tenant.space.pk, date_range=window)


def _case(module, name, makers):
    operation = key(module, name)
    return operation, window_case(operation, by_range, makers)


CASES = dict([
    _case("operations.reports_accounting", "build_accounting_journal", ((money_moved, HALF_OPEN),)),
    _case("operations.reports_tax_returns", "build_documents_register", ((issued, HALF_OPEN),)),
    _case("operations.reports_tax_returns", "build_tax_summary", ((issued_with_tax, HALF_OPEN),)),
    _case("operations.reports_tax_returns", "build_gstr3b", ((issued_with_tax, HALF_OPEN),)),
    _case("operations.reports_bookkeeping_fy", "build_receipts_payments", ((money_moved, (True, True, True, False)),)),  # opening balance
    _case("operations.reports_money_methods", "build_money_methods", ((money_moved, HALF_OPEN),)),
])
DATABASE_CASES = set(CASES)
