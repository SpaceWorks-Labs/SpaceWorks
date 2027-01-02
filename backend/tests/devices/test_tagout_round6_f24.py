"""After-stop review round 5 (F24, F26, F27): a report never holds a stop back, and clears the warning only when it
must have been made after the start could still be carried out. No database."""
from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.utils import timezone

from apps.machines import tagout_sessions
from tests.devices.test_tagout_round5_f17 import offs, pauses
from tests.devices.test_tagout_starts_f8 import Hold, bridge, start  # noqa: F401 - fixture and fakes


def report(state, power=None, *, ago=10, observed_ahead=None):
    now = timezone.now()
    observed = now - timedelta(seconds=ago) if observed_ahead is None else now + timedelta(seconds=observed_ahead)
    return SimpleNamespace(state=state, payload={"power": power} if power else {}, observed_at=observed,
                           received_at=now - timedelta(seconds=ago))


def check(monkeypatch, bridge, status, *, runs=True):
    told = Hold(monkeypatch, bridge, status=status).run()
    assert told["stop_queued"] is True and len(offs(bridge)) + len(pauses(bridge)) >= 1
    assert told["may_still_run"] is runs


@pytest.mark.parametrize("command, status", [
    (("resume", None), lambda: report("idle")), (("power", {"on": True}), lambda: report("idle")),
    (("power", {"on": True}), lambda: report("idle", "off")),
])
def test_a_report_made_before_a_fetched_start_is_carried_out_settles_nothing(monkeypatch, bridge, command, status):
    row = start(bridge, *command)
    bridge.lease()
    row.created_at = timezone.now() - timedelta(seconds=20)
    check(monkeypatch, bridge, status())


def confirmed(bridge, *command, ago):
    row = start(bridge, *command)
    bridge.ack(bridge.lease())
    row.created_at = row.completed_at = timezone.now() - timedelta(seconds=ago)
    return row


def test_an_adapter_clock_that_runs_fast_clears_nothing(monkeypatch, bridge):
    confirmed(bridge, "resume", ago=10)
    check(monkeypatch, bridge, report("idle", ago=20, observed_ahead=220))


@pytest.mark.parametrize("command, status, runs", [
    (("power", {"on": True}), lambda: report("idle"), True), (("power", {"on": True}), lambda: report("idle", "off"), False),
    (("resume", None), lambda: report("idle"), False),
])
def test_idle_says_nothing_about_the_power(monkeypatch, bridge, command, status, runs):
    confirmed(bridge, *command, ago=600)
    check(monkeypatch, bridge, status(), runs=runs)


def test_a_start_closed_by_a_stop_is_settled_only_after_its_time_to_run_out(monkeypatch, bridge):
    row = start(bridge, "power", {"on": True})
    bridge.lease()
    bridge.later(1)
    stop = bridge.send("control", "power", {"on": False})
    stop.status = "failed"
    row.completed_at = timezone.now() - timedelta(seconds=900)  # closed by the server long before the report
    check(monkeypatch, bridge, report("idle", "off"))  # it may act until expires_at, which is still ahead
    row.expires_at = timezone.now() - timedelta(seconds=900)
    assert Hold(monkeypatch, bridge, status=report("idle", "off")).run()["may_still_run"] is False


def test_a_stop_about_to_run_out_is_sent_again(monkeypatch, bridge):
    start(bridge, "power", {"on": True})
    bridge.lease()
    bridge.later(1)
    old = bridge.send("control", "power", {"on": False})
    old.expires_at = timezone.now() + timedelta(seconds=10)
    Hold(monkeypatch, bridge).run()
    assert len(offs(bridge)) == 2


def test_one_session_that_stays_open_leaves_a_row_and_the_others_are_closed(monkeypatch):
    written, closed = [], []
    monkeypatch.setattr(tagout_sessions, "transaction", SimpleNamespace(atomic=nullcontext))
    monkeypatch.setattr(tagout_sessions, "record", lambda actor, action, **kw: written.append((action, kw["meta"])))
    first, second = (SimpleNamespace(pk=n, machine_id=3, makerspace=None) for n in (1, 2))

    def broken():
        raise RuntimeError("one bad row")

    assert tagout_sessions._one(first, broken, None) is False
    assert tagout_sessions._one(second, lambda: closed.append(2), None) is True
    assert closed == [2] and written == [("machine_session.close_failed", {"machine_id": 3})]


def test_the_session_sweep_tries_what_is_still_open(monkeypatch):
    from apps.tenant_migration import gate_runtime
    done = []
    row = SimpleNamespace(pk=1, machine_id=3, makerspace_id=1, makerspace=None)
    monkeypatch.setattr(tagout_sessions, "_still_open", lambda limit: [(row, lambda found, actor: done.append(found))])
    monkeypatch.setattr(tagout_sessions, "transaction", SimpleNamespace(atomic=nullcontext))
    monkeypatch.setattr(gate_runtime, "fanout_tenant_write", lambda *a, **k: nullcontext(True))
    counts = {}
    tagout_sessions.retry_open(timezone.now(), counts, 10)
    assert done == [row] and counts == {"tagged_out_closed": 1}


@pytest.mark.parametrize("held_from, billed", [(None, 60), (20, 20), (-5, 0)])
def test_nobody_is_charged_for_the_time_after_the_tag_out(monkeypatch, held_from, billed):
    started = timezone.now() - timedelta(minutes=60)
    held = None if held_from is None else started + timedelta(minutes=held_from)
    chain = SimpleNamespace(order_by=lambda name: SimpleNamespace(values_list=lambda *a, **k: SimpleNamespace(
        first=lambda: held)))
    monkeypatch.setattr(tagout_sessions, "MachineDowntime", SimpleNamespace(
        objects=SimpleNamespace(filter=lambda *a, **k: chain)))
    end = tagout_sessions.billable_end(3, started, started + timedelta(minutes=60))
    assert end == started + timedelta(minutes=billed)


def test_a_slow_adapter_clock_does_not_hide_a_machine_started_by_hand(monkeypatch, bridge):
    row = start(bridge, "power", {"on": True})
    bridge.ack(bridge.lease())
    bridge.later(1)
    bridge.send("control", "power", {"on": False})
    bridge.ack(bridge.lease())
    stop = bridge.commands[-1]
    row.completed_at = stop.completed_at = timezone.now() - timedelta(seconds=120)
    status = report("running", "on", ago=5, observed_ahead=-200)  # arrives now, stamped before the stop
    check(monkeypatch, bridge, status)


def test_a_confirmed_pause_does_not_settle_an_earlier_power_on(monkeypatch, bridge):
    confirmed(bridge, "power", {"on": True}, ago=600)
    bridge.later(1)
    bridge.send("control", "pause")
    bridge.ack(bridge.lease())
    told = Hold(monkeypatch, bridge).run()
    assert told["may_still_run"] and told["stop_queued"] and len(offs(bridge)) == 1
