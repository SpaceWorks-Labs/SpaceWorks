"""The venue fee says its currency; a charged fee keeps the one it was charged in (screens-03-r2 F6)."""
from types import SimpleNamespace

import pytest

from apps.events import serializers_ticketing_staff as staff


@pytest.mark.parametrize("payment,answer", [(None, "INR"), ({"pk": 8, "currency": "USD"}, "USD")])
def test_the_fee_sends_its_currency(monkeypatch, payment, answer):
    monkeypatch.setattr(staff, "space_currency", lambda _obj: "INR")
    monkeypatch.setattr(staff.VenueFeeSerializer, "_payment", lambda self, _obj: payment, raising=False)
    assert staff.VenueFeeSerializer().get_currency(SimpleNamespace(pk=1)) == answer
    assert "currency" in staff.VenueFeeSerializer().fields
