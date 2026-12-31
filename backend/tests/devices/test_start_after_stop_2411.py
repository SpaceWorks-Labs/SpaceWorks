"""A start pressed before the last stop, arriving after it, is refused (decision 2411). No database."""
import uuid
from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from apps.accounts.models import User
from apps.devices import services_adapter_commands as commands
from apps.devices import services_adapter_jobs, services_printer_jobs, stop_jobs, stop_marks
from apps.devices.models import AdapterCommand, Device, DeviceCommand
from apps.devices.serializers_adapter import CommandCreateSerializer, JobCreateSerializer
from apps.devices.serializers_printers import JobCreateSerializer as PrinterJobCreateSerializer
from apps.devices.services_adapter_core import AdapterError
from apps.devices.stop_commands import is_stop
from apps.machines.models import MachineServiceRequest
from tests.devices.adapter_command_store import Bridge, _holds

MACHINE = 7
STOPS = [("control", "pause", {}), ("control", "cancel", {}), ("control", "power", {"on": False}),
         ("job.dispatch", "cancel_job", {"job_id": str(uuid.uuid4())})]
STARTS = [("resume", {}), ("power", {"on": True})]


@pytest.fixture
def bridge(monkeypatch):
    bridge = Bridge(monkeypatch, ["control", "job.dispatch"])
    bridge.on_machine(MACHINE)
    monkeypatch.setattr(stop_jobs, "cancel_waiting_jobs", lambda stop: None)  # its own tests cover it
    monkeypatch.setattr(stop_marks, "_may_read_who", lambda actor, space, user: False)
    return bridge


def start(bridge, command="resume", params=None, key=None, **body):
    row = commands.enqueue(User(pk=5), bridge.binding.pk, "control", command, params or {}, idempotency_key=key, **body)
    row.created_at = bridge.now
    return row


def refused(run):
    with pytest.raises(AdapterError) as caught:
        run()
    assert (caught.value.status_code, str(caught.value.detail["code"])) == (409, "machine_stopped")
    return caught.value.detail


@pytest.mark.parametrize("command", STARTS)
@pytest.mark.parametrize("stop", STOPS)
def test_a_stop_the_screen_did_not_know_refuses_the_start(bridge, stop, command):
    bridge.send(*stop)  # queued, not yet carried out
    queued = len(bridge.commands)
    refused(lambda: start(bridge, *command, after_stop=None))
    refused(lambda: start(bridge, *command, after_stop=uuid.uuid4()))
    assert len(bridge.commands) == queued and len(bridge.audits) == 1


def test_a_screen_that_knew_the_newest_stop_may_start_twice(bridge):
    first = bridge.send("control", "pause")
    bridge.later(5)
    second = bridge.send("control", "cancel")
    refused(lambda: start(bridge, after_stop=first.pk))
    assert start(bridge, after_stop=second.pk).status == "queued"
    assert start(bridge, "power", {"on": True}, after_stop=second.pk).status == "queued"


def test_without_the_field_or_without_any_stop_nothing_changes(bridge):
    assert start(bridge, after_stop=None).status == "queued"
    bridge.send("control", "pause")
    assert start(bridge).status == "queued"


@pytest.mark.parametrize("stop", STOPS)
def test_a_stop_is_never_refused_by_the_field(bridge, stop):
    bridge.send("control", "pause")
    capability, command, params = stop
    row = commands.enqueue(User(pk=5), bridge.binding.pk, capability, command, params, after_stop=None)
    assert row.status == "queued"


def test_an_automatic_stop_counts_and_says_it_was_automatic(bridge, monkeypatch):
    stop = bridge.power_off(monkeypatch)
    stop.status = "failed"  # tried, so somebody has to look first
    detail = refused(lambda: start(bridge, after_stop=None))
    assert str(detail["automatic"]) == "true" and "stopped_by" not in detail


def test_the_name_is_only_for_who_may_read_it(bridge, monkeypatch):
    stop = bridge.send("control", "pause")
    stop.created_by = User(pk=9, username="bina")
    assert "stopped_by" not in refused(lambda: start(bridge, after_stop=None))
    monkeypatch.setattr(stop_marks, "_may_read_who", lambda actor, space, user: user == 9)
    assert str(refused(lambda: start(bridge, after_stop=None))["stopped_by"]) == "bina"


@pytest.mark.parametrize(("audit", "confined", "known", "may"), [
    (True, None, True, True), (False, None, True, False), (True, "q", True, False), (True, None, False, False)])
def test_who_stopped_follows_the_audit_log(monkeypatch, audit, confined, known, may):
    from apps.audit import member_scope

    monkeypatch.setattr(stop_marks.rbac, "can", lambda actor, action, space: audit)
    monkeypatch.setattr(member_scope, "member_scope_q", lambda actor, space: confined)
    monkeypatch.setattr(member_scope, "known_actors",
                        lambda context, space: SimpleNamespace(knows_staff=lambda user: known))
    assert stop_marks._may_read_who(User(pk=5), 1, 9) is may


def test_another_machine_does_not_count_and_a_new_binding_of_this_one_does(bridge):
    other = bridge.bind(["control"])
    bridge.bindings.append(other)
    bridge.on_machine(MACHINE + 1, other)
    old, bridge.binding = bridge.binding, other
    bridge.send("control", "pause")
    bridge.binding = old
    assert start(bridge, after_stop=None).status == "queued"
    bridge.on_machine(MACHINE, other)
    refused(lambda: start(bridge, after_stop=None))  # the same stop, now on a second adapter of this machine


def test_a_retry_of_an_accepted_start_answers_the_first_one_and_a_refused_one_stays_refused(bridge):
    key = str(uuid.uuid4())
    first = start(bridge, key=key, after_stop=None)
    bridge.send("control", "power", {"on": False})
    assert start(bridge, key=key, after_stop=None).pk == first.pk and first.result_code == "superseded"
    other = str(uuid.uuid4())
    refused(lambda: start(bridge, key=other, after_stop=None))
    refused(lambda: start(bridge, key=other, after_stop=None))


@pytest.mark.parametrize(("capability", "command", "params"), STOPS + [
    ("control", "resume", {}), ("control", "power", {"on": True}), ("job.dispatch", "other", {}),
    ("locate.indicate", "indicate", {"mode": "clear"}), ("locate.calibrate", "clear", {}), ("door.access", "unlock", {})])
def test_the_query_names_the_stops_that_move_a_machine(capability, command, params):
    row = AdapterCommand(capability=capability, command=command, params=params)
    moves = not capability.startswith("locate.")
    assert _holds(row, stop_marks.STOPS) is (moves and is_stop(capability, command, params))


@pytest.mark.parametrize("serializer", [CommandCreateSerializer, JobCreateSerializer, PrinterJobCreateSerializer])
def test_absent_is_not_the_same_as_none_known(serializer):
    body = {"capability": "control", "command": "resume", "service_request_id": 1, "binding_id": str(uuid.uuid4()),
            "external_job_id": "a"}
    body = {key: value for key, value in body.items() if key in serializer().fields}
    for extra, present in (({}, False), ({"after_stop": None}, True), ({"after_stop": str(uuid.uuid4())}, True)):
        checked = serializer(data={**body, **extra})
        assert checked.is_valid(), checked.errors
        assert ("after_stop" in checked.validated_data) is present
    assert not serializer(data={**body, "after_stop": "12:00"}).is_valid()


class Passed(Exception):
    """The job row would now be written."""


def _passed(**kwargs):
    raise Passed


def _one(row):
    query = SimpleNamespace(first=lambda: row)
    query.filter = lambda *args, **kwargs: query
    return query


def _job_world(monkeypatch, bridge, module, kind):
    """Everything a job route asks before it writes, stubbed; the stop check stays the real one."""
    request = SimpleNamespace(status=MachineServiceRequest.Status.IN_PROGRESS, assigned_machine_id=MACHINE, pk=1)
    machine = SimpleNamespace(pk=MACHINE, is_active=True)
    bridge.device.kind, bridge.device.makerspace = kind, bridge.space
    monkeypatch.setattr(module, "transaction", SimpleNamespace(atomic=nullcontext))
    monkeypatch.setattr(module, "lock_printer_tenant", lambda pk: bridge.space)
    monkeypatch.setattr(module, "lock_domain_parent", lambda spaces, queryset, **kwargs: _one(
        request if queryset.model is MachineServiceRequest else machine))
    monkeypatch.setattr(module, "request_in_scope", lambda actor, row: True)
    monkeypatch.setattr(module, "authorize_staff", lambda *args: None)
    monkeypatch.setattr(Device, "objects", SimpleNamespace(
        select_for_update=lambda: SimpleNamespace(get=lambda **kw: bridge.device, filter=lambda **kw: _one(bridge.device))))
    monkeypatch.setattr(DeviceCommand, "objects", SimpleNamespace(create=_passed))


def _adapter_job(monkeypatch, bridge):
    module = services_adapter_jobs
    _job_world(monkeypatch, bridge, module, Device.Kind.ADAPTER)
    binding = SimpleNamespace(pk=1, makerspace_id=1, machine_id=MACHINE, device_id=bridge.device.pk, enabled=True,
                              capabilities=["job.dispatch"])
    monkeypatch.setattr(module, "scoped_binding", lambda actor, pk: binding)
    monkeypatch.setattr(module, "AdapterBinding", SimpleNamespace(
        TargetType=SimpleNamespace(MACHINE="machine"), objects=SimpleNamespace(select_for_update=lambda: _one(binding))))
    return lambda **body: module.create_job(User(pk=5), 1, 1, **body)


def _printer_job(monkeypatch, bridge):
    module = services_printer_jobs
    _job_world(monkeypatch, bridge, module, Device.Kind.PRINTER)
    binding = SimpleNamespace(machine=None, machine_id=MACHINE, enabled=True)
    rows = _one(binding)
    rows.values = lambda *names: _one({"device_id": bridge.device.pk})
    monkeypatch.setattr(module, "scope_printers", lambda actor, queryset: rows)
    monkeypatch.setattr(module, "PrinterDeviceBinding", SimpleNamespace(objects=SimpleNamespace(
        all=lambda: None, filter=rows.filter, select_for_update=lambda: rows)))
    return lambda **body: module.create_job(User(pk=5), 1, binding_id=1, service_request_id=1, external_job_id="a", **body)


@pytest.mark.parametrize("route", [_adapter_job, _printer_job])
def test_a_job_route_refuses_behind_a_stop_it_did_not_know(monkeypatch, bridge, route):
    create = route(monkeypatch, bridge)
    with pytest.raises(Passed):
        create(after_stop=None)
    stop = bridge.send("control", "pause")
    refused(lambda: create(after_stop=None))
    for body in ({}, {"after_stop": stop.pk}):
        with pytest.raises(Passed):
            create(**body)
