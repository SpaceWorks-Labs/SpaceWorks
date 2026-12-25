"""backend-B25-r8 F3: a lost dispute is counted, for a group order too. No database."""
from decimal import Decimal as D
from types import SimpleNamespace as NS

import pytest

from apps.events import place_money as module
from apps.payments.models import Refund


@pytest.mark.parametrize(("lost", "own", "rest", "provider", "unknown"), [
    (300, False, 100, 100, 0),  # the whole order was taken back: each place's full price
    (100, False, 100, 0, 100),  # nobody can say whose
    (110, True, 100, 100, 0),  # one ticket and an add-on: never more than the place paid
    (0, False, 100, 0, 0),
])
def test_what_a_lost_dispute_takes(monkeypatch, lost, own, rest, provider, unknown):
    monkeypatch.setattr(Refund, "counted_total", classmethod(lambda cls, payment, capture=None: D(0)))
    payment = NS(amount=D(300))

    assert module._disputed(payment, lost=D(lost), own=own, rest=D(rest), unknown=D(0)) == (provider, unknown)
