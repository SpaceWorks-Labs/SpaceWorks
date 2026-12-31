"""A tagged-out machine is not started from the console, and a tag-out calls back what waits (F8, F9). No database."""
import uuid
from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.utils import timezone

from apps.accounts.models import User
from apps.devices import services_adapter_commands as commands
from apps.devices import services_adapter_jobs, services_commands, services_printer_jobs, stop_jobs, stop_marks, tagout_hold
from apps.devices.errors_printers import PrinterConflict
from apps.devices.models import AdapterCommand, AdapterStatus, DeviceCommand, PrinterJob
from apps.devices.services_adapter_core import AdapterError
from apps.machines import tagout
from apps.machines.tagout import MachineTaggedOut
from tests.adapter_conformance.mock_adapter import MockAdapter
from tests.devices.adapter_command_store import Bridge, _Live
from tests.devices.test_start_after_stop_2411 import MACHINE, STARTS, STOPS, _adapter_job, _printer_job, stopped

REAL = tagout_hold.refuse_tagged_out, tagout_hold.open_since, tagout_hold.held_out
SINCE = timezone.now()


@pytest.fixture
def bridge(monkeypatch):
    bridge = Bridge(monkeypatch, ["control", "job.dispatch"])
    bridge.on_machine(MACHINE)
    monkeypatch.setattr(stop_jobs, "cancel_waiting_jobs", lambda stop: None)
    monkeypatch.setattr(stop_marks, "_may_read_who", lambda actor, space: False)
    return bridge


def tag(monkeypatch, tagged=True):
    """The machine's tag-out as the rule itself reads it; only the database row is faked."""
    row = SimpleNamespace(started_at=SINCE) if tagged else None
    machine = SimpleNamespace(pk=MACHINE, makerspace=None)
    for name, real in zip(("refuse_tagged_out", "open_since", "held_out"), REAL):
        monkeypatch.setattr(tagout_hold, name, real)
    monkeypatch.setattr(commands, "held_out", REAL[2])
    monkeypatch.setattr(tagout_hold, "_machine", lambda pk: machine if pk == MACHINE else None)
    monkeypatch.setattr(tagout, "open_tagout", lambda found: row)
    monkeypatch.setattr(tagout_hold, "open_tagout", lambda found: row)


def start(bridge, command="resume", params=None, key=None):
    return commands.enqueue(User(pk=5), bridge.binding.pk, "control", command, params or {}, idempotency_key=key)


def refused(run):
    with pytest.raises(MachineTaggedOut) as caught:
        run()
    assert (caught.value.status_code, str(caught.value.detail["code"])) == (409, "machine_tagged_out")


@pytest.mark.parametrize("command", STARTS)
def test_a_tagged_out_machine_takes_no_start(monkeypatch, bridge, command):
    tag(monkeypatch)
    refused(lambda: start(bridge, *command))
    assert bridge.commands == [] and bridge.audits == []


@pytest.mark.parametrize("stop", STOPS)
def test_a_tag_out_never_refuses_or_delays_a_stop(monkeypatch, bridge, stop):
    tag(monkeypatch)
    row = commands.enqueue(User(pk=5), bridge.binding.pk, *stop)
    assert row.status == "queued" and bridge.lease()["command_id"] == str(row.pk)


@pytest.mark.parametrize("route", [_adapter_job, _printer_job])
def test_no_job_is_sent_to_a_tagged_out_machine(monkeypatch, bridge, route):
    create = route(monkeypatch, bridge)
    tag(monkeypatch)
    refused(create)


@pytest.mark.parametrize("command", STARTS)
def test_a_start_queued_before_the_tag_out_is_never_handed_out(monkeypatch, bridge, command):
    row = start(bridge, *command)
    tag(monkeypatch)
    assert bridge.lease() is None
    assert (row.status, row.result_code) == ("failed", "machine_tagged_out")


def test_a_retry_answers_the_old_result_and_queues_nothing_anew(monkeypatch, bridge):
    key = str(uuid.uuid4())
    first = start(bridge, key=key)
    tag(monkeypatch)
    bridge.lease()
    assert start(bridge, key=key).pk == first.pk and first.status == "failed"
    refused(lambda: start(bridge, key=str(uuid.uuid4())))
    tag(monkeypatch, tagged=False)  # released: nothing cancelled comes back by itself
    assert bridge.lease() is None and start(bridge, key=key).status == "failed"
    assert len(bridge.commands) == 1


class Hold:
    """The rows a tag-out reads and writes, in memory; the functions under test are the real ones."""

    def __init__(self, monkeypatch, bridge, status=None, jobs=()):
        self.bridge, self.cancelled = bridge, []
        bridge.binding.machine_id = MACHINE
        for binding in bridge.bindings:
            binding._state.fields_cache["status"] = status  # nothing reported unless the test says so
        monkeypatch.setattr(tagout_hold, "_bindings", lambda machine, capability: _Bindings(
            [b for b in bridge.bindings if capability in b.capabilities]))
        monkeypatch.setattr(tagout_hold, "AdapterCommand", SimpleNamespace(objects=_Queue(bridge.commands), Status=AdapterCommand.Status))
        monkeypatch.setattr(PrinterJob, "objects", _Jobs(list(jobs)))
        monkeypatch.setattr(tagout_hold, "lock_job_parents", lambda device, rows: None)
        monkeypatch.setattr(DeviceCommand, "objects", SimpleNamespace(select_for_update=lambda **kw: SimpleNamespace(
            get=lambda pk: next(job.command for job in jobs if job.command_id == pk))))
        monkeypatch.setattr(services_commands, "cancel_command",
                            lambda space, device, command, **kw: self.cancelled.append((command.pk, kw["code"])))
        monkeypatch.setattr(tagout_hold, "audit", commands.audit)
        monkeypatch.setattr(tagout_hold, "transaction", SimpleNamespace(on_commit=lambda run, robust=False: None))
        monkeypatch.setattr(commands, "supersede_starts", lambda row, now: None)
        monkeypatch.setattr("apps.devices.services_adapter_webhook.wake", lambda *args, **kwargs: None)

    def run(self):
        machine = SimpleNamespace(pk=MACHINE, makerspace_id=1, makerspace=self.bridge.space)
        return tagout_hold.hold_machine(machine, User(pk=5))


class _Bindings(list):
    def filter(self, **lookups):
        return _Bindings(b for b in self if b.device.pk == lookups["device"].pk)

    def first(self):
        return self[0] if self else None


class _Queue(_Live):
    """``binding__machine_id`` is the only machine of this bridge."""

    def filter(self, *queries, **lookups):
        lookups.pop("binding__machine_id", None)
        return _Iterable(_Live(self.store).filter(*queries, **lookups).rows, self.store)


class _Iterable(_Live):
    def __init__(self, rows, store):
        super().__init__(rows)
        self.base = store

    def iterator(self, chunk_size=None):
        return iter(self.rows)

    def order_by(self, *names):
        return _Iterable(list(reversed(self.rows)), self.base)

    def create(self, **values):
        row = AdapterCommand(**values)
        self.base.append(row)
        return row


class _Jobs:
    def __init__(self, rows):
        self.rows = rows

    def select_related(self, *names):
        return self

    def filter(self, **lookups):
        return self

    def order_by(self, *names):
        return list(self.rows)


def job(bridge, status, attempts=0):
    command = DeviceCommand(pk=len(str(status)) + attempts, status=status, attempts=attempts)
    return SimpleNamespace(pk=uuid.uuid4(), command=command, command_id=command.pk, device=bridge.device)


def queued_stops(bridge):
    return [(row.capability, row.command, row.params) for row in bridge.commands if row.status == "queued"]


def test_a_tag_out_cancels_a_waiting_start_and_sends_nothing_else(monkeypatch, bridge):
    row = start(bridge)
    told = Hold(monkeypatch, bridge).run()
    assert (row.status, row.result_code) == ("failed", "machine_tagged_out")
    assert told == {"stop_queued": False, "may_still_run": False} and queued_stops(bridge) == []


@pytest.mark.parametrize(("command", "stop"), [(("resume", {}), ("control", "pause", {})),
                                              (("power", {"on": True}), ("control", "power", {"on": False}))])
@pytest.mark.parametrize("carried_out", [False, True])
def test_what_an_adapter_fetched_gets_a_stop_and_is_reported_as_maybe_running(monkeypatch, bridge, command, stop, carried_out):
    row = start(bridge, *command)
    leased = bridge.lease()
    if carried_out:
        bridge.ack(leased)
    told = Hold(monkeypatch, bridge).run()
    assert told == {"stop_queued": True, "may_still_run": True} and queued_stops(bridge) == [stop]
    assert row.status == ("succeeded" if carried_out else "failed")


def test_after_a_stop_that_was_carried_out_no_further_stop_is_owed(monkeypatch, bridge):
    start(bridge, "power", {"on": True})
    bridge.ack(bridge.lease())
    bridge.later(1)
    bridge.send("control", "power", {"on": False})
    bridge.ack(bridge.lease())
    assert Hold(monkeypatch, bridge).run() == {"stop_queued": False, "may_still_run": False}


@pytest.mark.parametrize(("status", "attempts", "cancelled", "fetched"), [
    ("queued", 0, True, False), ("queued", 1, True, True), ("leased", 1, True, True),
    ("acknowledged", 1, False, True)])
def test_a_tag_out_calls_back_the_jobs_and_stops_what_was_fetched(monkeypatch, bridge, status, attempts, cancelled, fetched):
    waiting = job(bridge, status, attempts)
    hold = Hold(monkeypatch, bridge, jobs=[waiting])
    told = hold.run()
    assert hold.cancelled == ([(waiting.command_id, "machine_tagged_out")] if cancelled else [])
    assert told == {"stop_queued": fetched, "may_still_run": fetched}
    assert queued_stops(bridge) == ([("job.dispatch", "cancel_job", {"job_id": str(waiting.pk)})] if fetched else [])


def test_without_an_adapter_that_can_fetch_the_stop_it_is_only_reported(monkeypatch, bridge):
    start(bridge)
    bridge.lease()
    bridge.device.status = "revoked"
    assert Hold(monkeypatch, bridge).run() == {"stop_queued": False, "may_still_run": True}


def test_tagging_out_holds_the_adapters_in_the_same_transaction(monkeypatch):
    from apps.separability import registry
    seen = []
    monkeypatch.setattr(registry, "runtime_active", lambda app: True)
    monkeypatch.setattr(tagout_hold, "hold_machine", lambda machine, actor: seen.append((machine, actor)) or {"x": 1})
    assert tagout._hold_adapters("machine", "actor") == {"x": 1} and seen == [("machine", "actor")]
    monkeypatch.setattr(registry, "runtime_active", lambda app: False)
    assert tagout._hold_adapters("machine", "actor") is None


def test_the_offline_list_of_a_tagged_out_machine_is_empty(monkeypatch, bridge):
    from apps.devices import services_adapter_offline as offline
    listed = []
    rows = SimpleNamespace(order_by=lambda name: SimpleNamespace(none=lambda: SimpleNamespace(
        iterator=lambda chunk_size: iter(())), iterator=lambda chunk_size: listed.append(1) or iter(())))
    monkeypatch.setattr(offline, "AdapterCredential", SimpleNamespace(objects=SimpleNamespace(
        select_related=lambda name: SimpleNamespace(filter=lambda **kw: rows))))
    monkeypatch.setattr(offline, "held_out", lambda machine_id: True)
    binding = SimpleNamespace(makerspace_id=1, target_type="machine", machine_id=MACHINE)
    assert offline.allowed_entries(binding, SINCE) == {} and listed == []


def test_the_screen_is_told_the_machine_is_tagged_out(monkeypatch, bridge):
    tag(monkeypatch)
    assert stop_marks.stop_note(User(pk=5), 1, machine_id=MACHINE)["tagged_out_since"] == SINCE


@pytest.mark.parametrize("started", ["command", "job"])
def test_the_line_goes_once_a_start_was_carried_out(monkeypatch, bridge, started):
    stop = stopped(bridge, 3 * 3600, 9)
    note = lambda: stop_marks.stop_note(User(pk=5), 1, machine_id=MACHINE)  # noqa: E731
    assert note()["last_stop_at"] == stop.created_at
    if started == "command":
        row = start(bridge)
        assert note()["last_stop_at"] == stop.created_at  # only asked for, not carried out
        bridge.ack(bridge.lease())  # the stop first, then the start
        row.created_at, row.status = timezone.now(), "succeeded"
    else:
        monkeypatch.setattr(stop_marks, "PrinterJob", SimpleNamespace(objects=SimpleNamespace(
            filter=lambda **kw: SimpleNamespace(exists=lambda: True))))
    assert (note()["last_stop_at"], note()["last_stop_id"]) == (None, str(stop.pk))


@pytest.mark.parametrize(("payload", "state", "stop"), [
    ({"power": "on"}, "idle", ("control", "power", {"on": False})),
    ({}, "running", ("control", "pause", {})), ({"power": "off"}, "idle", None)])
def test_a_machine_the_adapter_reports_as_on_gets_a_stop(monkeypatch, bridge, payload, state, stop):
    reported = AdapterStatus(payload=payload, state=state)
    told = Hold(monkeypatch, bridge, status=reported).run()
    assert queued_stops(bridge) == ([stop] if stop else []) and told["stop_queued"] is bool(stop)


@pytest.mark.parametrize("call", ["ack", "progress", "files"])
def test_the_adapter_of_a_job_the_tag_out_cancelled_is_told_to_undo_it(monkeypatch, bridge, call):
    """The shipped adapter (the conformance mock) leases, has the job at the vendor, and only then acknowledges."""
    module = services_adapter_jobs
    command = DeviceCommand(pk=1, kind=module.KIND, status=DeviceCommand.Status.CANCELLED, last_error_code="machine_tagged_out")
    job = SimpleNamespace(pk=uuid.uuid4(), external_job_id="pending-1", progress_percent=0)
    monkeypatch.setattr(module, "transaction", SimpleNamespace(atomic=nullcontext))
    monkeypatch.setattr(module, "require_adapters", lambda space: None)
    monkeypatch.setattr(module, "lock_printer_tenant", lambda space: None)
    monkeypatch.setattr(module, "adapter_device", lambda principal, **kwargs: bridge.device)
    monkeypatch.setattr(module, "owned_job", lambda device, job_id, **kwargs: (job, command))
    monkeypatch.setattr(module, "live_target", lambda *args, **kwargs: None)
    principal = SimpleNamespace(makerspace_id=1)
    body = {"lease_token": "t" * 32, "external_job_id": "vendor-1"}

    def post(path, sent=None):
        if path == "jobs/lease":  # leased before the tag-out, so the adapter holds it
            return 200, {"job": {"job_id": str(job.pk), "lease_token": body["lease_token"]}}
        try:
            if call == "ack":
                module.acknowledge(principal, job.pk, sent)
            elif call == "progress":
                module.progress(principal, job.pk, {"progress_percent": 1})
            else:
                module._own_job(principal, job.pk, device=bridge.device)  # what ``files`` asks first
        except (AdapterError, PrinterConflict) as error:
            return 409, {"code": str(getattr(error, "detail", {}).get("code", "conflict"))}
        return 200, {}

    adapter = MockAdapter(SimpleNamespace(post=post))
    assert adapter.lease_job("vendor-1") is None and adapter.stopped_jobs == ["vendor-1"]
