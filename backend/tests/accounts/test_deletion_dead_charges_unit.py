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
    charges = [NS(pk=1, way=""), NS(pk=2, way="checked"), NS(pk=3, way="bank")]
    rows = MagicMock()
    rows.__iter__.side_effect = lambda: iter(charges)
    monkeypatch.setattr(Payment, "objects", Mock(filter=Mock(return_value=rows)))
    monkeypatch.setattr(membership_charge_holds, "money_under_way", lambda payment: payment.way)
    blockers.open_obligations([4], None)
    assert asked == {"payments.Payment": {"pk__in": [1]}}  # and no refund, loan or booking is left out


def test_the_clean_up_and_the_deletion_check_use_one_rule():
    sql = str(Payment.objects.filter(membership_left_charges.dead_unpaid()).query)
    assert "membership_term" in sql and "revoked" in sql and "expired" in sql
