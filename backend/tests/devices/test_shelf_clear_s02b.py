"""Clear reaches the pointer that is lit, also when the saved position is gone or moved (screens-02b-r4 F10)."""
from types import SimpleNamespace

import pytest

from apps.accounts.models import User
from apps.devices import services_shelf_pointer as shelf
from tests.devices.adapter_command_store import Bridge

POINT = {"mode": "point", "pose": {"pan": 1}, "duration_seconds": 15}


@pytest.fixture
def world(monkeypatch):
    bridge = Bridge(monkeypatch, ["locate.indicate"])
    second, third = bridge.bind(["locate.indicate"]), bridge.bind(["locate.indicate"])
    camera = bridge.bind(["media.snapshot"])
    bridge.bindings.extend([second, third, camera])
    world = SimpleNamespace(bridge=bridge, first=bridge.binding, second=second, third=third, me=User(pk=5), other=User(pk=6), covers=None)
    monkeypatch.setattr(shelf, "authorize", lambda *args, **kwargs: None)
    monkeypatch.setattr(shelf, "_queue", shelf._queue.__wrapped__)
    monkeypatch.setattr("apps.makerspaces.models.Makerspace.objects",
                        SimpleNamespace(filter=lambda **kw: SimpleNamespace(first=lambda: bridge.space)))
    monkeypatch.setattr(shelf, "_resolve", lambda space, keys: {
        key: world.covers and SimpleNamespace(binding=world.covers) for key in keys})
    return world


def light(world, binding, actor):
    row = shelf._queue(world.bridge.space, binding, POINT, actor, "devices.adapter_shelf_shown", {})
    row.created_at = world.bridge.now
    return row


def cleared(world):
    rows = shelf.clear(world.me, 1, "item", "7")
    assert all(row.params == {"mode": "clear"} for row in rows)
    return {row.binding.pk for row in rows}


def test_a_deleted_position_still_switches_the_lit_pointer_off(world):
    shown = light(world, world.first, world.me)
    assert cleared(world) == {world.first.pk, world.second.pk, world.third.pk}
    assert shown.result_code == "superseded"


def test_a_position_moved_to_another_pointer_switches_both_off(world):
    light(world, world.first, world.me)
    world.covers = world.second
    assert cleared(world) == {world.first.pk, world.second.pk}


def test_somebody_elses_light_and_an_old_one_of_my_own_stay_as_they_are(world):
    light(world, world.third, world.me)
    world.bridge.later(shelf.MAX_LIGHT_SECONDS + shelf.COMMAND_TTL_SECONDS + 1)
    light(world, world.first, world.other)
    world.covers = world.second
    assert cleared(world) == {world.second.pk}


@pytest.mark.django_db(transaction=True)
def test_the_query_for_my_own_lights():
    from tests.shelf_pointer.pointer_case import pointer_case
    case = pointer_case("clear-lit")
    from apps.devices.models import AdapterBinding
    binding = AdapterBinding.objects.get(pk=case["pointer_binding"])
    shelf._queue(case["space"], binding, POINT, case["manager"], "devices.adapter_shelf_shown", {})
    assert [row.pk for row in shelf._lit_by(case["manager"], case["space"].pk)] == [binding.pk]
