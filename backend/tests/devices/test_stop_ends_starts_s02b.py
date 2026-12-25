"""A stop ends every earlier start the adapter has not confirmed (screens-02b-r4 F1, F2)."""
import uuid
from datetime import timedelta

import pytest
from django.urls import reverse
from rest_framework.exceptions import NotFound

from apps.devices.models import AdapterCommand
from apps.devices.services_adapter_core import AdapterError
from apps.devices.stop_commands import is_stop
from tests.devices.adapter_command_store import Bridge

ON, OFF = {"on": True}, {"on": False}
POINT, CLEAR = {"mode": "point", "pose": {"pan": 1}, "duration_seconds": 15}, {"mode": "clear"}


def test_what_counts_as_a_stop():
    stops = [("control", "pause", {}), ("control", "cancel", {}), ("control", "power", OFF), ("locate.indicate", "indicate", CLEAR),
             ("locate.calibrate", "clear", {}), ("job.dispatch", "cancel_job", {})]
    assert all(is_stop(*row) for row in stops)
    others = [("control", "resume", {}), ("control", "power", ON), ("control", "power", {}), ("control", "power", {"on": 0}),
              ("locate.indicate", "indicate", POINT), ("locate.calibrate", "jog", {}), ("locate.calibrate", "aim", {}),
              ("door.access", "unlock", {}), ("media.snapshot", "snapshot", {})]
    assert not any(is_stop(*row) for row in others)


def test_a_power_on_handed_out_before_a_power_off_never_comes_back(monkeypatch):
    bridge = Bridge(monkeypatch, ["control"])
    bridge.send("control", "power", ON)
    on = bridge.lease()
    bridge.later(5)
    bridge.send("control", "power", OFF)
    off = bridge.lease()
    assert off["params"] == OFF
    bridge.ack(off)
    bridge.later(61)  # past the lease of the power-on
    assert bridge.lease() is None
    with pytest.raises(AdapterError) as refused:  # a late ack does not reopen it
        bridge.ack(on)
    assert (refused.value.status_code, refused.value.detail["code"]) == (409, "command_superseded")
    row = bridge.commands[0]
    assert (row.status, row.result_code, row.lease_token_digest) == (AdapterCommand.Status.FAILED, "superseded", None)
    closed = [meta for action, meta in bridge.audits if action == "devices.adapter_command_delivery_failed"]
    assert closed == [{"binding_id": str(bridge.binding.pk), "command_id": on["command_id"], "reason": "superseded"}]


def test_a_refused_late_ack_leaves_the_stop_next_in_line(monkeypatch):
    """screens-02b-r5 F2: 404 would tell a bridge that the space switched it off, and to wait."""
    bridge = Bridge(monkeypatch, ["control"])
    bridge.send("control", "power", ON)
    on = bridge.lease()
    off = bridge.send("control", "power", OFF)
    with pytest.raises(AdapterError):
        bridge.ack(on, "failed")
    assert bridge.commands[0].status == "failed" and bridge.lease()["command_id"] == str(off.pk)
    with pytest.raises(NotFound):  # an id this adapter does not own
        bridge.ack({"command_id": str(uuid.uuid4()), "lease_token": on["lease_token"]})


@pytest.mark.parametrize("stop", [("pause", {}), ("cancel", {}), ("power", OFF)])
def test_each_machine_stop_closes_a_waiting_resume_and_power_on_and_nothing_else(monkeypatch, stop):
    bridge = Bridge(monkeypatch, ["control", "door.access"])
    resume, on, pause = bridge.send("control", "resume"), bridge.send("control", "power", ON), bridge.send("control", "pause")
    del pause
    unlock = AdapterCommand(pk=uuid.uuid4(), binding=bridge.binding, capability="door.access", command="unlock", params={})
    bridge.commands.append(unlock)
    newer_stop = bridge.send("control", *stop)
    assert {row.result_code for row in (resume, on)} == {"superseded"}
    assert (unlock.status, newer_stop.status) == ("queued", "queued")
    later = bridge.send("control", "resume")
    assert later.status == "queued"  # a start sent after the stop is the person's newer wish


def test_switching_the_light_off_closes_every_earlier_light_and_move(monkeypatch):
    bridge = Bridge(monkeypatch, ["locate.indicate", "locate.calibrate"])
    single, aim = bridge.send("locate.indicate", "indicate", POINT), bridge.send("locate.calibrate", "aim", {"pose": {"pan": 1}})
    shown, jog = bridge.shelf(POINT), bridge.send("locate.calibrate", "jog", {"dx": 1, "dy": 0})
    bridge.lease()
    clear = bridge.shelf(CLEAR)
    assert {row.result_code for row in (single, aim, shown, jog)} == {"superseded"}
    leased = bridge.lease()
    assert leased["command_id"] == str(clear.pk)
    bridge.ack(leased)
    bridge.later(61)
    assert bridge.lease() is None


def test_the_automatic_power_off_and_another_target(monkeypatch):
    bridge = Bridge(monkeypatch, ["control"])
    on = bridge.send("control", "power", ON)
    other = AdapterCommand(pk=uuid.uuid4(), binding=bridge.bind(["control"]), capability="control", command="resume", params={})
    bridge.commands.append(other)
    bridge.power_off(monkeypatch)
    assert (on.result_code, other.status) == ("superseded", "queued")


def test_a_stop_is_handed_out_before_older_commands_of_other_machines(monkeypatch):
    bridge = Bridge(monkeypatch, ["control"])
    elsewhere = bridge.bind(["control"])
    bridge.bindings.append(elsewhere)
    older = [AdapterCommand(pk=uuid.uuid4(), makerspace=bridge.space, device=bridge.device, binding=elsewhere, device_key_version=1,
                            capability="control", command="resume", params={}, created_at=bridge.now, expires_at=bridge.now + timedelta(minutes=9))
             for _ in range(2)]
    bridge.commands.extend(older)
    bridge.later(5)
    off = bridge.send("control", "power", OFF)
    on = bridge.send("control", "power", ON)  # a newer wish for the same machine still comes after the stop
    order = []
    while (leased := bridge.lease()) is not None:
        order.append(leased["command_id"])
        bridge.ack(leased)
    assert order[0] == str(off.pk) and order[-1] == str(on.pk) and len(order) == 4


def test_a_stop_pressed_again_is_a_new_command_once_the_first_one_ended(monkeypatch):
    """screens-02b-r4 F2: "sent" is said only for a command that is on its way."""
    bridge, key = Bridge(monkeypatch, ["control"]), str(uuid.uuid4())
    first = bridge.send("control", "pause", key=key)
    assert bridge.send("control", "pause", key=key) is first  # still waiting: the same press, answered once
    leased = bridge.lease()
    assert bridge.send("control", "pause", key=key) is first  # still with the adapter
    bridge.ack(leased, "failed")
    second = bridge.send("control", "pause", key=key)
    assert second is not first and second.status == "queued"
    assert bridge.send("control", "pause", key=key) is second
    assert bridge.lease()["command_id"] == str(second.pk)


def test_a_start_that_ended_is_still_answered_once(monkeypatch):
    bridge, key = Bridge(monkeypatch, ["control"]), str(uuid.uuid4())
    first = bridge.send("control", "resume", key=key)
    bridge.ack(bridge.lease())
    assert bridge.send("control", "resume", key=key) is first
    assert len(bridge.commands) == 1


@pytest.mark.django_db(transaction=True)
def test_the_routes_never_lease_an_old_power_on_again(settings):
    from django.utils import timezone
    from tests.parity_0120.adapter_api.adapter_case import adapter_case, call
    case = adapter_case("stop-ends-start")
    url = reverse("devices:admin-adapter-binding-command", args=[case["binding_id"]])
    send = lambda on: case["client"].post(url, {"capability": "control", "command": "power", "params": {"on": on}}, format="json")  # noqa: E731
    assert send(True).status_code == 201
    first = call(case, "devices:device-adapter-command-lease").data["command"]
    assert send(False).status_code == 201
    off = call(case, "devices:device-adapter-command-lease").data["command"]
    assert off["params"] == OFF
    AdapterCommand.objects.filter(status="leased").update(lease_expires_at=timezone.now() - timedelta(seconds=1))
    row = AdapterCommand.objects.get(pk=first["command_id"])
    assert (row.status, row.result_code) == ("failed", "superseded")
    late = call(case, "devices:device-adapter-command-ack", [first["command_id"]], {"lease_token": first["lease_token"], "outcome": "succeeded"})
    assert (late.status_code, late.data["code"]) == (409, "command_superseded")
    again = call(case, "devices:device-adapter-command-lease").data["command"]
    assert again["command_id"] == off["command_id"]
