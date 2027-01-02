"""A calibration move has a time limit and a stop (screens-02b-r4 F5)."""
from types import SimpleNamespace

import pytest

from apps.accounts.models import User
from apps.devices import services_adapter_locate as locate
from apps.devices.adapters import registry
from apps.devices.adapters.schema import errors
from apps.devices.stop_commands import is_cancelled_by, is_stop
from tests.devices.adapter_command_store import Bridge

ME = User(pk=5)
MOVES = {"aim": lambda pk: locate.aim(ME, pk, {"kind": "pan_tilt", "pan_deg": 1, "tilt_deg": 2}),
         "jog": lambda pk: locate.jog(ME, pk, 1, 0)}


@pytest.fixture
def bridge(monkeypatch):
    bridge = Bridge(monkeypatch, ["locate.calibrate"])
    monkeypatch.setattr(locate, "scoped_binding", lambda actor, pk: bridge.binding)
    return bridge


@pytest.mark.parametrize("move", MOVES)
@pytest.mark.parametrize(("config", "seconds"), [({}, 60), ({"max_on_seconds": 20}, 20), ({"max_on_seconds": 600}, 60)])
def test_every_move_says_how_long_the_light_may_stay_on(bridge, move, config, seconds):
    bridge.binding.config = config
    command = MOVES[move](bridge.binding.pk)
    assert command.params["duration_seconds"] == seconds
    assert errors(registry.command_schema("locate.calibrate", move), command.params) == []


@pytest.mark.parametrize("move", MOVES)
def test_the_stop_reaches_a_pointer_that_can_only_be_calibrated(bridge, move):
    moved = MOVES[move](bridge.binding.pk)
    moved.created_at = bridge.now
    stop = locate.indicate(ME, bridge.binding.pk, "", "", mode="clear")
    assert (stop.capability, stop.command, stop.params) == ("locate.calibrate", "clear", {})
    assert moved.result_code == "superseded"
    stop.created_at = bridge.now
    assert bridge.lease()["command_id"] == str(stop.pk)


def test_a_pointer_that_can_point_gets_the_usual_clear(bridge):
    bridge.binding.capabilities = ["locate.calibrate", "locate.indicate"]
    stop = locate.indicate(ME, bridge.binding.pk, "", "", mode="clear")
    assert (stop.capability, stop.params) == ("locate.indicate", {"mode": "clear"})


def test_a_stop_never_ends_another_stop():
    row = lambda capability, command, params: SimpleNamespace(capability=capability, command=command, params=params)  # noqa: E731
    clears = [row("locate.calibrate", "clear", {}), row("locate.indicate", "indicate", {"mode": "clear"})]
    assert all(is_stop(c.capability, c.command, c.params) for c in clears)
    assert not any(is_cancelled_by(a, b) for a in clears for b in clears)
    assert all(is_cancelled_by(c, row("locate.calibrate", "jog", {})) for c in clears)
