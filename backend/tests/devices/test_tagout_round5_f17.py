"""After-stop review round 4 (F17 to F21): only a stop that can be fetched counts, one failure costs no other stop,
and nothing after the save takes a tag-out back. No database."""
import uuid
from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.utils import timezone

from apps.devices import services_adapter_jobs, tagout_hold
from apps.machines import tagout
from apps.machines import models as machine_models
from tests.devices.test_tagout_starts_f8 import MACHINE, Hold, bridge, job, start  # noqa: F401 - fixture and fakes


def fetched_start_with_a_waiting_stop(bridge):
    start(bridge, "power", {"on": True})
    bridge.lease()
    bridge.later(1)
    return bridge.send("control", "power", {"on": False})


def pauses(bridge):
    return [row for row in bridge.commands if row.command == "pause"]


def offs(bridge):
    return [row for row in bridge.commands if row.params == {"on": False}]


@pytest.mark.parametrize("gone", ["expired", "key changed"])
def test_a_stop_nobody_will_fetch_is_queued_again(monkeypatch, bridge, gone):
    old = fetched_start_with_a_waiting_stop(bridge)
    if gone == "expired":
        old.expires_at = timezone.now() - timedelta(seconds=1)  # still reads "queued": nobody has asked since
    else:
        bridge.device.key_version = 2
    told = Hold(monkeypatch, bridge).run()
    assert told == {"stop_queued": True, "may_still_run": True, "unreachable": False}
    assert len(offs(bridge)) == 2
    assert bridge.lease()["command_id"] == str(offs(bridge)[1].pk)  # the returning adapter is handed the new one


@pytest.mark.parametrize("gone", ["revoked", "binding off"])
def test_an_adapter_that_cannot_be_reached_is_said_to_be(monkeypatch, bridge, gone):
    fetched_start_with_a_waiting_stop(bridge)
    if gone == "revoked":
        bridge.device.status = "revoked"
    else:
        bridge.binding.enabled = False
    assert Hold(monkeypatch, bridge).run() == {"stop_queued": False, "may_still_run": True, "unreachable": True}
    assert len(offs(bridge)) == 1


def test_a_waiting_stop_that_can_be_fetched_is_not_sent_twice(monkeypatch, bridge):
    fetched_start_with_a_waiting_stop(bridge)
    assert Hold(monkeypatch, bridge).run()["stop_queued"] is True
    assert len(offs(bridge)) == 1


def test_one_broken_job_costs_no_other_stop(monkeypatch, bridge):
    start(bridge, "power", {"on": True})
    bridge.lease()
    jobs = [job(bridge, "acknowledged", 1), job(bridge, "acknowledged", 1)]
    hold = Hold(monkeypatch, bridge, jobs=jobs)

    def broken_once(device, rows, seen=[]):  # noqa: B006
        seen.append(1)
        if len(seen) == 1:
            raise RuntimeError("one bad row")

    monkeypatch.setattr(tagout_hold, "lock_job_parents", broken_once)
    assert hold.run() == {"stop_queued": False, "may_still_run": True, "unreachable": False}
    assert [row.command for row in bridge.commands if row.command in ("power", "cancel_job")][-2:] == ["power", "cancel_job"]
    assert len(offs(bridge)) == 1
    assert ("devices.adapter_safety_failed", {"step": "tagout_hold", "machine_id": MACHINE}) in bridge.audits


def test_the_retry_gives_every_job_its_own_stop(monkeypatch, bridge):
    since = timezone.now() - timedelta(seconds=5)
    jobs = [job(bridge, "acknowledged", 1), job(bridge, "acknowledged", 1)]
    Hold(monkeypatch, bridge, jobs=jobs)
    bridge.binding.machine_id = MACHINE
    machine = SimpleNamespace(pk=MACHINE, makerspace_id=1, makerspace=bridge.space)
    tagout_hold.hold_machine(machine, None, since=since)
    tagout_hold.hold_machine(machine, None, since=since)
    assert sorted(row.params["job_id"] for row in bridge.commands) == sorted(str(row.pk) for row in jobs)


def report(state, power, *, age=0, received_ago=0):
    now = timezone.now()
    return SimpleNamespace(state=state, payload={"power": power} if power else {},
                           observed_at=now - timedelta(seconds=age), received_at=now - timedelta(seconds=received_ago))


@pytest.mark.parametrize("status, runs", [
    (lambda: report("idle", None), False), (lambda: report("offline", "off"), False), (lambda: report("idle", "on"), True),
    (lambda: report("idle", None, age=3600), True),  # observed before the start
    (lambda: report("idle", None, received_ago=3600), True),  # an old report says nothing about now
])
def test_a_fresh_later_off_or_idle_report_settles_a_start(monkeypatch, bridge, status, runs):
    row = start(bridge)
    bridge.ack(bridge.lease())
    row.created_at = row.completed_at = timezone.now() - timedelta(seconds=600)
    told = Hold(monkeypatch, bridge, status=status()).run()
    assert told["may_still_run"] is runs
    assert told["stop_queued"] is True and len(offs(bridge)) + len(pauses(bridge)) == 1  # sent whatever is reported


def test_a_tagged_out_machine_gets_no_file_even_for_an_acknowledged_job(monkeypatch):
    monkeypatch.setattr(services_adapter_jobs, "signed_read_admission", lambda *a, **k: nullcontext(object()))
    running = SimpleNamespace(machine_id=MACHINE, state="awaiting")
    monkeypatch.setattr(services_adapter_jobs, "_own_job",
                        lambda *a, **k: (None, running, SimpleNamespace(status="acknowledged")))
    monkeypatch.setattr(services_adapter_jobs, "held_out", lambda machine_id: True)
    with pytest.raises(services_adapter_jobs.AdapterError) as refused:
        services_adapter_jobs.files(None, uuid.uuid4())
    assert refused.value.detail["code"] == "command_superseded"


@pytest.mark.parametrize("broken", ["sessions", "notify"])
def test_no_step_after_the_save_can_take_the_tag_out_back(monkeypatch, broken):
    from apps.machines import access, tagout_sessions
    machine = SimpleNamespace(pk=MACHINE, makerspace=None, makerspace_id=1, is_active=True)
    saved = SimpleNamespace(pk=1)

    class Downtimes:
        objects = SimpleNamespace(create=lambda **kw: saved, select_for_update=lambda: SimpleNamespace(
            filter=lambda **kw: []))

    monkeypatch.setattr(machine_models, "MachineDowntime", Downtimes)
    monkeypatch.setattr(tagout, "_lock", lambda found: machine)
    monkeypatch.setattr(access, "can_operate_machine", lambda actor, found: True)
    monkeypatch.setattr(tagout, "record", lambda *a, **k: None)
    monkeypatch.setattr(tagout, "transaction", SimpleNamespace(atomic=nullcontext))
    monkeypatch.setattr(tagout, "_hold_adapters", lambda found, actor: None)

    def fail(*args, **kwargs):
        raise RuntimeError("unexpected")

    monkeypatch.setattr(tagout_sessions, "close_open", fail if broken == "sessions" else lambda *a: True)
    monkeypatch.setattr(tagout, "_notify", fail if broken == "notify" else lambda *a: None)
    row = tagout.tag_out.__wrapped__(machine, None, "Lens")
    assert row is saved
    assert bool((row.adapter_hold or {}).get("session_not_closed")) is (broken == "sessions")
