"""The server's own power off reaches a machine that is on, and never cuts a person's time short (screens-02b-r5 F5)."""
from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace

import pytest

from apps.devices import services_adapter_safety as safety
from apps.audit.models import AuditLog
from apps.devices.models import AdapterStatus, PrinterJob
from apps.machines import sessions_service
from apps.machines.models import MachineSession, SupervisedSession
from tests.devices.adapter_command_store import Bridge, _Live

ON, OFF, MACHINE = {"on": True}, {"on": False}, 7


class Lab:
    """A machine that reports ``idle``, over rows in memory. Minutes pass only when a test says so."""

    def __init__(self, monkeypatch, **config):
        self.bridge = Bridge(monkeypatch, ["control", "status"])
        self.binding, self.sessions, self.ended = self.bridge.binding, [], []
        self.bridge.on_machine(MACHINE)
        self.binding.config = config
        self.status = AdapterStatus(binding=self.binding, makerspace=self.bridge.space, state="idle", payload={},
                                    observed_at=self.bridge.now, received_at=self.bridge.now)
        self.binding.status = self.status
        self.jobs, self.supervised = [], []
        for model, rows in ((MachineSession, self.sessions), (PrinterJob, self.jobs), (SupervisedSession, self.supervised)):
            monkeypatch.setattr(model, "objects", _Live(rows))
        monkeypatch.setattr(AuditLog, "objects", _Logs(self.bridge.audits))
        monkeypatch.setattr(safety, "lock_tenant", lambda pk: self.bridge.space)
        monkeypatch.setattr(safety, "type_defaults", lambda binding: {})
        monkeypatch.setattr(safety, "effective_max_seconds", lambda binding, machine: config["max_session_minutes"] * 60)
        monkeypatch.setattr(safety, "transaction", SimpleNamespace(atomic=nullcontext))
        monkeypatch.setattr("apps.devices.stop_jobs.cancel_waiting_jobs", lambda stop: None)
        monkeypatch.setattr(sessions_service, "stop", self._stop)

    def _stop(self, session, **kwargs):
        self.ended.append(session)
        session.ended_at, session.stop_reason = kwargs["at"], kwargs["reason"]

    def report(self, state="idle", power=None):
        payload = {} if power is None else {"power": power}
        on_at = safety.track_switched_on(self.status, self.bridge.now, power)
        payload |= {} if on_at is None else {"switched_on_at": on_at}
        since = safety.track_idle(self.status, state, self.bridge.now, power)
        self.status.state, self.status.payload = state, payload | ({} if since is None else {"idle_since": since})
        self.status.observed_at = self.status.received_at = self.bridge.now

    def later(self, minutes):
        self.bridge.later(minutes * 60)

    def power(self, params, outcome="succeeded"):
        row = self.bridge.send("control", "power", params)
        if outcome:
            self.bridge.ack(self.bridge.lease(), outcome)
        return row

    def session(self):
        row = SimpleNamespace(pk=len(self.sessions) + 3, started_at=self.bridge.now, ended_at=None, stop_reason="",
                              machine_id=MACHINE, machine=None)
        self.sessions.append(row)
        return row

    def idle_off(self):
        done = safety.power_off_if_idle(self.binding, self.bridge.now)
        self._stamp(done)
        return done

    def limits(self):
        before = len(self.bridge.commands)
        ended, _warned = safety.enforce_session_limits(self.binding, self.bridge.now)
        self._stamp(len(self.bridge.commands) > before)
        return ended, len(self.bridge.commands) - before

    def _stamp(self, queued):
        if queued:
            self.bridge.commands[-1].created_at = self.bridge.now


class _Logs:
    def __init__(self, audits):
        self.audits = audits

    def filter(self, *, action, meta__step, **_lookups):
        found = any(name == action and meta["step"] == meta__step for name, meta in self.audits)
        return SimpleNamespace(exists=lambda: found)


def test_a_machine_switched_on_again_is_switched_off_when_the_session_ends(monkeypatch):
    lab = Lab(monkeypatch, max_session_minutes=30)
    lab.session()
    lab.later(25)
    lab.power(OFF)
    lab.later(1)
    lab.power(ON)
    lab.later(5)
    assert lab.limits() == (1, 1)
    assert lab.bridge.commands[-1].params == OFF


@pytest.mark.parametrize(("outcome", "queued"), [("failed", 1), ("expired", 1), ("succeeded", 0), (None, 0)])
def test_only_a_power_off_that_waits_or_was_done_counts_at_the_end_of_a_session(monkeypatch, outcome, queued):
    lab = Lab(monkeypatch, max_session_minutes=30)
    lab.session()
    lab.later(28)
    row = lab.power(OFF, None if outcome == "expired" else outcome)
    if outcome == "expired":
        row.status = "expired"
    lab.later(3)
    assert lab.limits() == (1, queued)


@pytest.mark.parametrize("evidence", ["an off from before the session", "its own button"])
def test_a_machine_that_is_on_without_a_power_on_command_is_switched_off_too(monkeypatch, evidence):
    lab = Lab(monkeypatch, max_session_minutes=5)
    if evidence == "its own button":
        lab.session()
    lab.power(OFF)
    lab.later(1)
    if evidence == "its own button":
        lab.report("running", power="on")
    else:
        lab.session()
    lab.later(6)
    assert lab.limits() == (1, 1)


@pytest.mark.parametrize("how", ["command", "button"])
def test_after_an_automatic_off_a_new_power_on_gets_the_full_idle_time_and_no_more(monkeypatch, how):
    lab = Lab(monkeypatch, auto_off_idle_minutes=3)
    lab.report(power="on")
    lab.later(4)
    lab.report(power="on")
    assert lab.idle_off() is True
    lab.bridge.ack(lab.bridge.lease())
    lab.later(1)
    lab.report(power="off")
    if how == "command":
        lab.power(ON)
    lab.report(power="on")
    lab.later(2)
    lab.report(power="on")
    assert lab.idle_off() is False  # two minutes: somebody has just switched it on
    lab.later(2)
    lab.report(power="on")
    assert lab.idle_off() is True  # inside ten minutes of the first power off, which no longer counts


def test_a_bridge_that_never_says_power_still_gives_the_time_after_a_power_on(monkeypatch):
    lab = Lab(monkeypatch, auto_off_idle_minutes=3)
    lab.report()
    lab.later(60)
    lab.power(ON)
    lab.later(1)
    lab.report()
    assert lab.idle_off() is False
    lab.later(3)
    assert lab.idle_off() is True


def test_an_idle_machine_is_not_switched_off_twice_or_during_a_session(monkeypatch):
    lab = Lab(monkeypatch, auto_off_idle_minutes=3)
    lab.report()
    lab.later(5)
    open_session = lab.session()
    assert lab.idle_off() is False
    lab.sessions.remove(open_session)
    assert lab.idle_off() is True
    lab.later(1)
    assert lab.idle_off() is False  # waiting
    lab.bridge.ack(lab.bridge.lease(), "failed")
    lab.later(5)
    assert lab.idle_off() is False  # failed: tried again after the cooldown, not every minute
    lab.later(6)
    assert lab.idle_off() is True
    lab.bridge.ack(lab.bridge.lease())
    lab.later(600)
    assert lab.idle_off() is False  # done, and no report since: nothing says that it is on
