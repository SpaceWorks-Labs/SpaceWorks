"""Decision 2412 without a database: the rows a person reads. Kept apart so each fails on its own behaviour."""
from types import SimpleNamespace as NS
from unittest.mock import MagicMock

from apps.operations import reports_finance_sources as sources
from apps.payments.models import Payment
from apps.payments.serializers import MemberPaymentSerializer

Subject = Payment.SubjectType


def test_the_finance_ledger_keeps_the_charge_and_owes_nothing_for_it(monkeypatch):
    charge = Payment(pk=5, makerspace_id=7, subject_type=Subject.BOOKING, subject_id=10, amount=20,
                     currency="usd", status=Payment.Status.PENDING)
    charge.created_at = charge.updated_at = "now"
    payments = MagicMock()
    payments.order_by.return_value = payments
    payments.iterator.return_value = [charge]
    monkeypatch.setattr(sources, "scoped_ids", lambda _space: [7])
    monkeypatch.setattr(sources, "uncollectable_ids", lambda _rows: {5}, raising=False)
    monkeypatch.setattr(sources, "Makerspace", MagicMock(**{"objects.filter.return_value": [NS(pk=7)]}))
    monkeypatch.setattr(sources, "Payment", MagicMock(
        **{"objects.filter.return_value": payments, "Status": Payment.Status}))
    for name in ("PaymentDocument", "ManualSettlement", "Refund"):
        model = MagicMock()
        model.objects.filter.return_value.filter.return_value = []
        model.objects.filter.return_value.select_related.return_value.order_by.return_value \
            .prefetch_related.return_value.iterator.return_value = []
        model.objects.filter.return_value.values_list.return_value = []
        monkeypatch.setattr(sources, name, model)
    (_space, row), = sources.finance_sources(7)
    assert (row["row_kind"], row["amount"], row["owed_amount"]) == ("charge", 20, 0)


def test_the_members_row_says_why_so_the_page_does_not_add_it_up():
    charge = Payment(pk=5, subject_type=Subject.BOOKING, status=Payment.Status.PENDING)
    said = MemberPaymentSerializer(context={"payment_offline": {"unplaced": {}},
                                            "uncollectable_payment_ids": {5}}).get_not_payable_reason(charge)
    assert "cancelled" in said
    assert MemberPaymentSerializer(context={"payment_offline": {"unplaced": {}}}).get_not_payable_reason(charge) == ""
