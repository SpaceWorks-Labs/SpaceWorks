"""unit-scope-wider-1 F11: a price save that refunds people of every unit needs staff of the whole space."""
from types import SimpleNamespace

import pytest
from rest_framework.exceptions import PermissionDenied

from apps.payments.price_drop import hook, preview

EVENT = SimpleNamespace(pk=4, makerspace_id=9, makerspace=SimpleNamespace(pk=9))
ACTOR = SimpleNamespace(pk=1)


@pytest.fixture
def limited(monkeypatch):
    monkeypatch.setattr(hook, "feature_enabled", lambda space, key: True)
    monkeypatch.setattr(hook, "is_narrowed", lambda *a: True)
    monkeypatch.setattr(hook, "holds_space_wide", lambda *a: False)
    monkeypatch.setattr(hook, "open_share", lambda *a, **k: pytest.fail("a refund case was opened"))


@pytest.mark.parametrize("previewing", [False, True])
@pytest.mark.parametrize("area", ["events", "bookings", "machines", "membership"])
def test_a_price_drop_that_refunds_people_needs_whole_space_staff(limited, area, previewing):
    collector = preview.Collector()
    token = preview._ACTIVE.set(collector if previewing else None)
    try:
        with pytest.raises(PermissionDenied) as refused:
            hook.on_price_change(ACTOR, EVENT.makerspace, area, target=None, find=lambda: [object()])
        assert refused.value.detail["code"] == "unit_scope_forbids" and not collector.items
        assert hook.on_price_change(ACTOR, EVENT.makerspace, area, target=None, find=lambda: []) == []
    finally:
        preview._ACTIVE.reset(token)


@pytest.mark.parametrize("narrowed,held", [(False, False), (True, True)])
def test_whole_space_staff_still_preview_the_refunds(limited, monkeypatch, narrowed, held):
    monkeypatch.setattr(hook, "is_narrowed", lambda *a: narrowed)
    monkeypatch.setattr(hook, "holds_space_wide", lambda *a: held)
    collector, item = preview.Collector(), SimpleNamespace(uncovered=False)
    token = preview._ACTIVE.set(collector)
    try:
        hook.on_price_change(ACTOR, EVENT.makerspace, "events", target=None, find=lambda: [item])
    finally:
        preview._ACTIVE.reset(token)
    assert collector.items == [item]
