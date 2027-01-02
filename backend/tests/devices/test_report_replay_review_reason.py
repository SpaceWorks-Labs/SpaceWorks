"""A repeated agent report gives the first answer again, why it was held included."""
import pytest

from tests.census.test_device_results_census_D02 import _integrated, _start_terminal

pytestmark = pytest.mark.django_db(transaction=True)


def test_a_repeated_report_keeps_the_first_review_reason(monkeypatch):
    held = "apps.devices.serializers_printers.awaits_staff_price"
    monkeypatch.setattr(held, lambda request: True)
    _case, _row, send = _integrated(auto=False)
    body = _start_terminal(send)
    first = send(body)
    assert (first.status_code, first.data["state"], first.data["review_reason"]) == (
        200, "needs_review", "material_unconfirmed")
    monkeypatch.setattr(held, lambda request: False)  # the price is settled after the first answer
    replay = send(body)
    assert (replay.status_code, replay.data) == (200, first.data)
