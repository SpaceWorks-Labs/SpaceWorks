"""B04-r2 F5, F6: what cannot be transferred. No database."""
from types import SimpleNamespace

import pytest

from apps.events import transfer_recipient
from apps.events.models import EventOrder
from apps.events.orders_errors import OrderRefused
from apps.payments.models import Payment


def _row(**values):
    return SimpleNamespace(pk=4, event=SimpleNamespace(makerspace_id=2), **{"is_crew": False, **values})


def _rows(found):
    return SimpleNamespace(filter=lambda **_: SimpleNamespace(exists=lambda: found))


@pytest.mark.parametrize("charge,order", [(True, False), (False, True)])
def test_a_place_with_something_owed_is_refused(monkeypatch, charge, order):
    monkeypatch.setattr(Payment, "objects", _rows(charge))
    monkeypatch.setattr(EventOrder, "objects", _rows(order))
    with pytest.raises(OrderRefused) as refused:
        transfer_recipient.require_nothing_owed(_row())
    assert refused.value.code == "payment_settlement_pending"


def test_a_crew_place_is_refused():
    with pytest.raises(OrderRefused) as refused:
        transfer_recipient.require_nothing_owed(_row(is_crew=True))
    assert refused.value.code == "transfer_not_allowed"
