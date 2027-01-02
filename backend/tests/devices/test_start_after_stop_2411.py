"""A start pressed before the last stop, arriving after it, is refused (decision 2411). No database."""
import uuid
from contextlib import contextmanager, nullcontext
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.utils import timezone

from apps.accounts import rbac
from apps.accounts.models import User
from apps.devices import services_adapter_commands as commands
from apps.devices import services_adapter_jobs, services_printer_jobs, stop_jobs, stop_marks
from apps.devices.models import AdapterCommand, Device, DeviceCommand
from apps.devices.serializers_adapter import CommandCreateSerializer, JobCreateSerializer
from apps.devices.serializers_printers import JobCreateSerializer as PrinterJobCreateSerializer
from apps.devices.services_adapter_core import AdapterError
from apps.devices.stop_commands import is_stop
from apps.makerspaces import colleague_names
from apps.machines.models import MachineServiceRequest
from tests.devices.adapter_command_store import Bridge, _holds

MACHINE = 7
_MAY_READ = stop_marks._may_read_who  # the real one: the fixture replaces the name
STOPS = [("control", "pause", {}), ("control", "cancel", {}), ("control", "power", {"on": False}),
         ("job.dispatch", "cancel_job", {"job_id": str(uuid.uuid4())})]
STARTS = [("resume", {}), ("power", {"on": True})]


@pytest.fixture
def bridge(monkeypatch):
    bridge = Bridge(monkeypatch, ["control", "job.dispatch"])
    bridge.on_machine(MACHINE)
    monkeypatch.setattr(stop_jobs, "cancel_waiting_jobs", lambda stop: None)  # its own tests cover it
    monkeypatch.setattr(stop_marks, "_may_read_who", lambda actor, space: False)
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
    monkeypatch.setattr(stop_marks, "_may_read_who", lambda actor, space: True)
    monkeypatch.setattr(colleague_names, "visible_user_ids", lambda actor, space, action: None)
    monkeypatch.setattr(rbac, "can", lambda actor, action, space: True)
    assert str(refused(lambda: start(bridge, after_stop=None))["stopped_by"]) == "bina"
    monkeypatch.setattr(colleague_names, "visible_user_ids", lambda actor, space, action: {3})  # one unit only
    assert str(refused(lambda: start(bridge, after_stop=None))["stopped_by"]) == "A colleague"


#: A view_audit role without the space itself reads no ``devices.*`` row of the log, so it is told of no name at all.
VIEWER = {rbac.Action.VIEW_AUDIT, rbac.Action.MANAGE_DEVICES, rbac.Action.MANAGE_MACHINES}
MANAGER = VIEWER | {rbac.Action.MANAGE_MAKERSPACE}


@pytest.mark.parametrize(("actions", "unit_members", "may"), [(MANAGER, None, True), (VIEWER, None, False),
                                                              (MANAGER, {3}, False)])
def test_who_stopped_follows_the_audit_log(monkeypatch, actions, unit_members, may):
    from apps.makerspaces import member_unit_scope

    monkeypatch.setattr(rbac, "effective_actions", lambda actor, space: actions)
    monkeypatch.setattr(member_unit_scope, "allowed_member_ids", lambda actor, space, action: unit_members)
    assert _MAY_READ(User(pk=5), 1) is may


@pytest.mark.parametrize("unreadable", ["", "none", [], {}, "\x00"])
@pytest.mark.parametrize(("capability", "command", "params"), STOPS + [("locate.calibrate", "clear", {})])
def test_a_stop_is_valid_whatever_it_says_about_an_earlier_stop(capability, command, params, unreadable):
    checked = CommandCreateSerializer(data={"capability": capability, "command": command, "params": params,
                                            "after_stop": unreadable})
    assert checked.is_valid(), checked.errors
    assert "after_stop" not in checked.validated_data


@pytest.mark.parametrize("unreadable", ["", "none", [], {}])
def test_a_start_with_an_unreadable_value_is_still_refused(unreadable):
    checked = CommandCreateSerializer(data={"capability": "control", "command": "resume", "params": {},
                                            "after_stop": unreadable})
    assert not checked.is_valid() and set(checked.errors) == {"after_stop"}


def note(bridge, actor=5):
    return stop_marks.stop_note(User(pk=actor), 1, machine_id=MACHINE)


def stopped(bridge, seconds_ago, by):
    row = bridge.send("control", "pause")
    row.created_at = timezone.now() - timedelta(seconds=seconds_ago)
    row.created_by_id = by
    return row


def test_the_screen_is_told_of_a_stop_of_the_last_day_by_the_servers_clock(bridge):
    assert note(bridge) == {"last_stop_id": None, "last_stop_at": None, "last_stop_age_seconds": None,
                            "last_stop_before_yours": False, "tagged_out_since": None}
    old = stopped(bridge, 24 * 3600 + 100, 9)
    assert (note(bridge)["last_stop_id"], note(bridge)["last_stop_at"]) == (str(old.pk), None)
    recent = stopped(bridge, 120, 9)
    told = note(bridge)
    assert (told["last_stop_id"], told["last_stop_at"]) == (str(recent.pk), recent.created_at)
    assert 120 <= told["last_stop_age_seconds"] < 150 and told["last_stop_before_yours"] is False


@pytest.mark.parametrize("by", [9, None])
def test_the_readers_own_later_stop_does_not_hide_the_one_before(bridge, by):
    theirs = stopped(bridge, 300, by)
    mine = stopped(bridge, 10, 5)
    told = note(bridge)
    assert (told["last_stop_id"], told["last_stop_at"], told["last_stop_before_yours"]) == (
        str(mine.pk), theirs.created_at, True)
    assert note(bridge, actor=9 if by else 8)["last_stop_at"] == mine.created_at  # to anybody else, mine is the news


def test_an_own_stop_alone_is_still_told(bridge):
    mine = stopped(bridge, 10, 5)
    assert (note(bridge)["last_stop_at"], note(bridge)["last_stop_before_yours"]) == (mine.created_at, False)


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


def _recorded(monkeypatch, bridge, module):
    """Record when the transaction opens and ends, the lock is taken and the last stop is read."""
    calls, read = [], stop_marks.last_stop

    @contextmanager
    def atomic():
        calls.append("begin")
        try:
            yield
        finally:
            calls.append("end")

    def lock(pk):
        calls.append("lock")
        return bridge.space

    monkeypatch.setattr(module, "transaction", SimpleNamespace(atomic=atomic, on_commit=lambda run, robust=False: None))
    monkeypatch.setattr(module, "lock_tenant" if module is commands else "lock_printer_tenant", lock)
    monkeypatch.setattr(stop_marks, "last_stop", lambda *args, **kw: (calls.append("read"), read(*args, **kw))[1])
    return calls


def test_a_command_reads_the_last_stop_inside_the_lock_that_writes_it(monkeypatch, bridge):
    calls = _recorded(monkeypatch, bridge, commands)
    create = AdapterCommand.objects.create
    monkeypatch.setattr(AdapterCommand.objects, "create", lambda **kw: (calls.append("create"), create(**kw))[1])
    start(bridge, after_stop=None)
    assert calls == ["begin", "lock", "read", "create", "end"]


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


@pytest.mark.parametrize(("route", "module"), [(_adapter_job, services_adapter_jobs),
                                               (_printer_job, services_printer_jobs)])
def test_a_job_route_reads_the_last_stop_inside_the_lock_that_writes_the_job(monkeypatch, bridge, route, module):
    create = route(monkeypatch, bridge)
    calls = _recorded(monkeypatch, bridge, module)

    def written(**kwargs):
        calls.append("create")
        raise Passed

    monkeypatch.setattr(DeviceCommand, "objects", SimpleNamespace(create=written))
    with pytest.raises(Passed):
        create(after_stop=None)
    assert calls == ["begin", "lock", "read", "create", "end"]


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
