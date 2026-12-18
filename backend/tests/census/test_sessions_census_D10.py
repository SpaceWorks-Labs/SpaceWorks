"""The derived machine-session state machine has no model status column."""
import ast
import inspect
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.hardware_requests.exceptions import workflow_exception_handler
from apps.machines import sessions_service as service, sessions_state as state
from apps.machines.models import MachineSession, MachineSessionAmendment, MachineUsageEntry
from apps.machines.sessions_rules import SessionRefused
from tests.machines.session_helpers import session_world
from tests.modules.switch_matrix_object_helpers import response_pair, rolled_back
from tests.census.support_census_D10 import snapshot

pytestmark = [pytest.mark.django_db, pytest.mark.area_machines]
OPERATIONS = ("stop", "amend", "assign", "confirm")
SCENARIOS = (("live", True, False), ("live", False, False),
             ("review", True, False), ("review", False, False),
             ("closed", True, False), ("closed", True, True))


def test_derived_status_and_public_mutator_inventory():
    returns = [node for node in ast.walk(ast.parse(inspect.getsource(state.status))) if isinstance(node, ast.Return)]
    values = {node.value for item in returns for node in ast.walk(item.value)
              if isinstance(node, ast.Constant) and isinstance(node.value, str)}
    assert values == {scenario[0] for scenario in SCENARIOS}
    public = {name for name, function in vars(service).items() if inspect.isfunction(function)
              and function.__module__ == service.__name__ and not name.startswith("_")}
    assert public == set(OPERATIONS) | {"start"}


def starting_session(w, status, attributed, confirmed):
    started = timezone.now() - timedelta(minutes=5)
    row = MachineSession.objects.create(makerspace=w.space, machine=w.machines[0],
        machine_type=w.machines[0].machine_type, member=w.member if attributed else None,
        source="staff" if attributed else "device", started_at=started,
        ended_at=None if status == "live" else started + timedelta(minutes=3),
        duration_minutes=0 if status == "live" else 3, flagged=status == "review" or confirmed)
    if confirmed:
        MachineSessionAmendment.objects.create(makerspace=w.space, session=row, kind="confirm",
                                               minutes=3, actor=w.staff)
    assert state.status(row) == status
    return row


def refusal(operation, status, attributed):
    if operation == "stop":
        return None if status == "live" else "session_closed"
    if status == "live":
        return "session_live"
    if status == "closed":
        return "session_final"
    if operation == "assign" and attributed:
        return "session_attributed"
    if operation == "confirm" and not attributed:
        return "session_unattributed"
    return None


def invoke(operation, row, w):
    if operation == "stop":
        return service.stop(row, actor=w.staff, reason="staff", at=row.started_at + timedelta(minutes=3))
    if operation == "amend":
        return service.amend(row, w.staff, minutes=2, reason="D10 correction")
    if operation == "assign":
        return service.assign(row, w.staff, member=w.member, reason="D10 attribution")
    return service.confirm(row, w.staff)


@pytest.mark.parametrize("operation", OPERATIONS)
def test_each_session_command_across_derived_states(operation):
    w = session_world("d10-sessions", billing=False)
    for status, attributed, confirmed in SCENARIOS:
        with rolled_back():
            row = starting_session(w, status, attributed, confirmed)
            before, audits = snapshot(), AuditLog.objects.count()
            amendments, usage = row.amendments.count(), MachineUsageEntry.objects.count()
            code = refusal(operation, status, attributed)
            if code:
                with pytest.raises(SessionRefused) as failure:
                    invoke(operation, row, w)
                assert response_pair(workflow_exception_handler(failure.value, {})) == (409, code)
                assert snapshot() == before
                assert AuditLog.objects.count() == audits
                continue
            result = invoke(operation, row, w)
            row.refresh_from_db()
            assert result.pk == row.pk
            destination = ("closed" if attributed else "review") if operation == "stop" else (
                "closed" if operation == "confirm" else "review")
            assert state.status(row) == destination
            action = {"stop": "stopped", "amend": "amended", "assign": "assigned", "confirm": "confirmed"}[operation]
            assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[audits:]) == ["machine_session." + action]
            assert row.amendments.count() == amendments + int(operation != "stop")
            finalized = operation == "confirm" or operation == "stop" and attributed
            assert MachineUsageEntry.objects.count() == usage + int(finalized)
            if operation == "amend":
                assert state.effective_minutes(row) == 2
            if operation == "assign":
                assert state.effective_member_id(row) == w.member.pk
            if operation == "stop":
                assert (row.duration_minutes, row.ended_at, row.stop_reason) == (
                    3, row.started_at + timedelta(minutes=3), "staff")


def test_start_creates_exactly_one_live_session_and_refuses_duplicate():
    w = session_world("d10-session-start", billing=False)
    machine = w.machines[0]
    machine.open_to_all_members = True
    machine.save(update_fields=["open_to_all_members"])
    now = timezone.now()
    audits, count = AuditLog.objects.count(), MachineSession.objects.count()
    row = service.start(w.machines[0], w.member, actor=w.staff, source="staff", now=now)
    assert (row.machine_id, row.member_id, row.started_at, row.ended_at, state.status(row)) == (
        w.machines[0].pk, w.member.pk, now, None, "live")
    assert MachineSession.objects.count() == count + 1
    assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[audits:]) == ["machine_session.started"]
    before = snapshot()
    with pytest.raises(SessionRefused) as failure:
        service.start(w.machines[0], w.member, actor=w.staff, source="staff", now=now)
    response = workflow_exception_handler(failure.value, {})
    assert response_pair(response) == (409, "session_already_live")
    # SessionRefused(APIException) recursively renders extras as ErrorDetail strings.
    assert response.data["session_id"] == str(row.pk)
    assert snapshot() == before
