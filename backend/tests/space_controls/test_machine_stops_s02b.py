"""A machine is stopped in every state of its space, and nothing else gets through with it (screens-02b-r4 F3, decision 2328)."""
import json
from contextlib import ExitStack, contextmanager
from types import SimpleNamespace
from unittest import mock

import pytest
from django.http import HttpResponse
from django.test import RequestFactory
from django.urls import get_resolver, reverse
from django.utils import timezone

from apps.makerspaces import servability
from apps.space_controls import machine_stops, write_policy
from apps.space_controls.errors import SpaceReadOnly, SpaceSuspended
from apps.tenant_migration import gate_runtime, late_write_gate
from apps.tenant_migration import middleware as gate_middleware
from apps.tenant_migration.gate_errors import SourceMigrationGateClosed
from tests.devices.adapter_command_store import Bridge

pytestmark = [pytest.mark.area_platform]
COMMAND, INDICATE, CLEAR = machine_stops.COMMAND_ROUTE, machine_stops.INDICATE_ROUTE, machine_stops.CLEAR_ROUTE
LEASE, ACK = "device-adapter-command-lease", "device-adapter-command-ack"


def control(command, **params):
    return {"capability": "control", "command": command, "params": params}


STOPS = [(COMMAND, control("pause")), (COMMAND, control("cancel")), (COMMAND, control("power", on=False)),
         (COMMAND, {"capability": "locate.indicate", "command": "indicate", "params": {"mode": "clear"}}),
         (INDICATE, {"mode": "clear"}), (CLEAR, {}), (LEASE, None), (ACK, {"lease_token": "x", "outcome": "succeeded"})]
OTHERS = [(COMMAND, control("resume")), (COMMAND, control("power", on=True)), (COMMAND, {}), (COMMAND, []), (COMMAND, "no json"),
          (COMMAND, {"capability": "door.access", "command": "unlock", "params": {"seconds": 5}}),
          (INDICATE, {"mode": "point", "target_type": "item", "target_id": "1"}), (INDICATE, {}),
          ("admin-shelf-show", {"mode": "clear"}), ("admin-adapter-aim", {"mode": "clear"}), ("admin-inventory", control("pause"))]
STATES = {"paused": (("suspended", None, ""), SpaceSuspended), "read-only": (("active", timezone.now(), "manual"), SpaceReadOnly)}


def request_for(body, method="post"):
    data = body if isinstance(body, str) else json.dumps(body)
    return getattr(RequestFactory(), method)("/api/v1/x", data="" if body is None else data, content_type="application/json")


@contextmanager
def space_in(row):
    with mock.patch("apps.makerspaces.models.Makerspace.objects") as spaces:
        spaces.filter.return_value.values_list.return_value.first.return_value = row
        yield


def through_the_gate(monkeypatch, name, body, *, method="post"):
    """The real middleware, with only the database look-ups answered here. True when the view was reached."""
    seen = {}

    def view(request):
        seen["refused"] = getattr(request, "source_gate_refusal", None) is not None
        if late_write_gate.pending(request):  # a self-concealing write: the gate is entered by the handler
            assert late_write_gate.pending(request) == (1,)
            request._source_gate_locks = ExitStack()
            try:
                late_write_gate.enter(request)
            except SourceMigrationGateClosed:
                seen["refused"] = True
        seen["states"] = servability.servable_states()
        return HttpResponse()

    @contextmanager
    def boundary(space_id):
        write_policy.assert_space_writable(space_id)
        yield

    monkeypatch.setattr(gate_middleware, "declaration_for", lambda match, method: None)
    monkeypatch.setattr(gate_middleware, "is_tenant_write", lambda declaration, method: False)
    monkeypatch.setattr(gate_middleware, "_http_route_targets", lambda request, match: ({1}, True))
    monkeypatch.setattr(gate_middleware, "_makerspace_ids", lambda *args: (1,))
    monkeypatch.setattr(gate_middleware, "_lifecycle_refusal", lambda exc, targets: exc)
    monkeypatch.setattr(gate_middleware, "boundary_tenant_write", boundary)
    monkeypatch.setattr(late_write_gate, "http_boundary_tenant_write", boundary)
    match = SimpleNamespace(view_name=f"devices:{name}", url_name=name, route="api/v1/x", kwargs={}, func=SimpleNamespace(cls=object))
    gate_middleware.SourceMigrationGateMiddleware(view)._write(request_for(body, method), match)
    return not seen["refused"], seen["states"]


def test_the_routes_named_here_exist():
    names = {pattern.name for resolver in get_resolver().url_patterns for pattern in _all(resolver)}
    assert {COMMAND, INDICATE, CLEAR} | machine_stops.BRIDGE_ROUTES <= names


def _all(resolver):
    for pattern in getattr(resolver, "url_patterns", [resolver]):
        yield from _all(pattern) if hasattr(pattern, "url_patterns") else [pattern]


@pytest.mark.parametrize("state", STATES)
@pytest.mark.parametrize(("name", "body"), STOPS)
def test_a_stop_reaches_its_view_in_a_closed_space(monkeypatch, state, name, body):
    with space_in(STATES[state][0]):
        reached, states = through_the_gate(monkeypatch, name, body)
    # The person's own permissions are looked up in a paused space too, so whoever may run the machine may stop it.
    assert reached and states == (servability.ACTIVE, servability.SUSPENDED)
    assert servability.servable_states() == (servability.ACTIVE,) and not write_policy.machine_stop_permitted()


@pytest.mark.parametrize("state", STATES)
@pytest.mark.parametrize(("name", "body"), OTHERS)
def test_everything_else_is_refused_as_before(monkeypatch, state, name, body):
    with space_in(STATES[state][0]):
        reached, states = through_the_gate(monkeypatch, name, body)
    assert not reached and states == (servability.ACTIVE,)


def test_another_method_or_another_kind_of_body_is_no_stop():
    form = RequestFactory().post("/x", {"mode": "clear"})
    for request in (request_for({"mode": "clear"}, "put"), form):
        with machine_stops.http_context(request, INDICATE):
            assert not write_policy.machine_stop_permitted()


@pytest.mark.parametrize("state", STATES)
def test_a_start_inside_a_request_let_in_as_a_stop_gets_the_ordinary_refusal(monkeypatch, state):
    row, refusal = STATES[state]
    monkeypatch.setattr(gate_runtime, "assert_write_allowed", write_policy.assert_space_writable)
    with space_in(row), write_policy.enforcing_read_only(), machine_stops.stops_context():
        write_policy.assert_space_writable(1)
        machine_stops.refuse_a_start(1, "control", "pause", {})
        with pytest.raises(refusal):
            machine_stops.refuse_a_start(1, "control", "power", {"on": True})
        assert write_policy.machine_stop_permitted()  # asking did not end the permit


def test_a_backup_lets_a_stop_through_and_a_move_does_not(monkeypatch):
    Gate = gate_runtime.SourceMigrationGate
    for purpose, passes in ((Gate.Purpose.BACKUP, True), (Gate.Purpose.MIGRATION, False), (Gate.Purpose.COPY_CAPTURE, False)):
        gate = Gate(makerspace_id=1, state=Gate.State.QUIESCED, purpose=purpose, presign_drain_until=timezone.now())
        rows = SimpleNamespace(only=lambda *names: SimpleNamespace(filter=lambda **kw: SimpleNamespace(first=lambda gate=gate: gate)))
        monkeypatch.setattr(Gate, "objects", rows)
        with pytest.raises(SourceMigrationGateClosed):
            gate_runtime._assert_source_gate_state(1)
        with machine_stops.stops_context():
            if passes:
                gate_runtime._assert_source_gate_state(1)
            else:
                with pytest.raises(SourceMigrationGateClosed):
                    gate_runtime._assert_source_gate_state(1)


@pytest.mark.parametrize("state", STATES)
def test_the_bridge_of_a_closed_space_gets_stops_and_nothing_else(monkeypatch, state):
    bridge = Bridge(monkeypatch, ["control", "door.access"])
    monkeypatch.setattr(gate_runtime, "assert_write_allowed", write_policy.assert_space_writable)
    monkeypatch.setattr("apps.devices.services_adapter_commands.adapters_enabled", lambda *args: True)
    on, unlock = bridge.send("control", "power", {"on": True}), bridge.send("door.access", "unlock", {"seconds": 5})
    with space_in(STATES[state][0]), write_policy.enforcing_read_only(), machine_stops.stops_context():
        assert bridge.lease() is None and on.status == "queued"
        off = bridge.send("control", "power", {"on": False})
        leased = bridge.lease()
        assert leased["command_id"] == str(off.pk)
        assert bridge.ack(leased)["status"] == "succeeded"
        assert bridge.lease() is None and unlock.status == "queued"
    with space_in(("active", None, "")), write_policy.enforcing_read_only(), machine_stops.stops_context():
        assert bridge.lease()["command_id"] == str(unlock.pk)  # open again: the same routes hand out everything


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("state", STATES)
def test_the_routes_of_a_closed_space(state):
    from apps.audit.models import AuditLog
    from apps.devices.models import AdapterCommand
    from apps.makerspaces.models import Makerspace
    from apps.space_controls.models import SpaceControlState
    from tests.parity_0120.adapter_api.adapter_case import adapter_case
    case = adapter_case(f"stop-{state}")
    url = reverse(f"devices:{COMMAND}", args=[case["binding_id"]])
    send = lambda on: case["client"].post(url, control("power", on=on), format="json")  # noqa: E731
    assert send(True).status_code == 201
    if state == "paused":
        Makerspace.objects.filter(pk=case["space"].pk).update(lifecycle_state="suspended")
    else:
        SpaceControlState.objects.update_or_create(makerspace=case["space"], defaults={
            "read_only_at": timezone.now(), "read_only_source": SpaceControlState.ReadOnlySource.MANUAL})
    assert case["sim"].post("commands/lease").data["command"] is None
    assert send(True).status_code == 423
    stopped = send(False)
    assert stopped.status_code == 201, stopped.data
    leased = case["sim"].post("commands/lease").data["command"]
    assert leased["params"] == {"on": False}
    done = case["sim"].post(f"commands/{leased['command_id']}/ack", {"lease_token": leased["lease_token"], "outcome": "succeeded"})
    assert done.status_code == 200
    assert AuditLog.objects.filter(action="devices.adapter_command_queued", actor=case["manager"], meta__command_id=stopped.data["id"]).count() == 1
    assert AdapterCommand.objects.filter(status="queued").count() == 0  # the older power-on ended with the stop
