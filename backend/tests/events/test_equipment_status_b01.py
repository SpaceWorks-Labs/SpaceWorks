"""backend-B01 F7: the "limited" band is the named share (no database)."""
import pytest

from apps.events import equipment_window


@pytest.mark.parametrize(("free", "lendable", "expected"), [
    (0, 10, "unavailable"), (2, 10, "limited"), (3, 10, "available"), (3, 11, "limited"), (1, 0, "unavailable")])
def test_limited_is_the_lowest_fifth(free, lendable, expected):
    assert equipment_window._status(free, lendable) == expected


def test_the_band_follows_the_constant(monkeypatch):
    monkeypatch.setattr(equipment_window, "LIMITED_SHARE", 0.5)
    assert equipment_window._status(5, 10) == "limited"
