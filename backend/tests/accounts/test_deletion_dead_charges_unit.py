"""Without a database: which unpaid charges the deletion check leaves out."""
from types import SimpleNamespace as NS
from unittest.mock import MagicMock, Mock

import pytest

from apps.accounts import account_deletion_blockers as blockers
from apps.makerspaces import membership_charge_holds, membership_left_charges
from apps.payments.models import Payment


@pytest.fixture
def asked(monkeypatch):
    """Every kind of open row is one empty answer; the filters of each question are kept."""
    seen = {}

    def every_row(model):
        rows = Mock()
        rows.filter.return_value = rows
        rows.exclude.side_effect = lambda **given: seen.setdefault(model._meta.label, given) and rows or rows
        rows.order_by.return_value.annotate.return_value.values.return_value.annotate.return_value.values_list.return_value = []
        return rows

    monkeypatch.setattr(blockers, "every_row", every_row)
    held = Mock()
    held.prefetch_related.return_value.filter.return_value.values_list.return_value.iterator.return_value = []
    monkeypatch.setattr("apps.payments.reconciliation.with_refunds", lambda _rows: held)
    return seen


def test_only_charges_without_money_on_its_way_are_left_out(monkeypatch, asked):
    term = "membership_term"
    charges = [NS(pk=1, way="", subject_type=term), NS(pk=2, way="checked", subject_type=term),
               NS(pk=3, way="bank", subject_type=term)]
    rows = MagicMock()
    rows.__iter__.side_effect = lambda: iter(charges)
    monkeypatch.setattr(Payment, "objects", Mock(filter=Mock(return_value=rows)))
    monkeypatch.setattr(membership_charge_holds, "money_under_way", lambda payment: payment.way)
    blockers.open_obligations([4], None)
    assert asked == {"payments.Payment": {"pk__in": [1]}}  # and no refund, loan or booking is left out


def test_an_application_is_left_out_only_while_it_cannot_be_paid(monkeypatch):
    real, asked = Payment.objects, Mock()
    asked.return_value = [NS(pk=pk, subject_type="membership_request", member="somebody", makerspace_id=7) for pk in (1, 2)]
    monkeypatch.setattr(Payment, "objects", Mock(filter=asked))
    monkeypatch.setattr(membership_charge_holds, "money_under_way", lambda _payment: "")
    payable = Mock()
    payable.filter.side_effect = lambda pk: Mock(exists=lambda: pk == 2)
    monkeypatch.setattr("apps.payments.admission_access.admission_payment_queryset", lambda _user, _space: payable)
    assert membership_left_charges.owed_no_more([4]) == [1]
    rule = asked.call_args.args[0]
    assert '"status" = active' in str(real.filter(rule).query)  # only of somebody whose membership has ended


def test_the_clean_up_and_the_deletion_check_use_one_rule():
    sql = str(Payment.objects.filter(membership_left_charges.dead_unpaid()).query)
    assert "membership_term" in sql and "revoked" in sql and "expired" in sql
