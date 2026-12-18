"""CX9 C6 cell 111 (machine_service): Hard Rules per exported machine-service workflow command.

Population (drift-guarded): ``apps.machines.service_workflow.__all__`` plus every audited command the
WP2 workflow census discovers. Each exported command is mapped to the proofs of its rules: forbidden
source states, one audit per allowed edge, collection authority, pickup-code / pay-before-pickup
preconditions and one charge per completion. Gaps proved here: a wrong pickup code refuses exactly
with no write; completion writes exactly one completion audit and a replay adds nothing; collecting
a job never changes the collector's authority (``rbac.can`` over every action, before == after).
"""
import pytest

from apps.accounts import rbac
from apps.audit.models import AuditLog
from apps.machines import role_scope, service_workflow as service
from apps.machines.models import MachineServiceRequest
from tests.census.cited_proofs_cx9_recon import assert_cited
from tests.machines.eta_helpers import job
from tests.machines.member_support_cx11b_g2 import member_world
from tests.machines.route_support_cx11b_g2 import command
from tests.machines.test_cross_audit_job_conditions_cx9_wp2 import snapshot
from tests.modules.switch_matrix_object_helpers import client_for, response_pair

pytestmark = [pytest.mark.django_db, pytest.mark.area_machine_service]
CENSUS = "tests/machines/test_workflow_census_cx9_wp2r3a.py"
EDGES = "tests/machines/test_cross_audit_allowed_job_edges_cx9_wp2.py::test_allowed_job_edge_restores_after_module_off_with_one_audit_and_no_replay_writes"
FORBIDDEN = f"{CENSUS}::test_every_discovered_command_refuses_every_forbidden_model_status_without_effect"
HERE = "tests/machines/test_service_hard_rules_cx9_recon.py"
COMMANDS = {
    "submit": [("tests/machines/test_submission_quota_creators_cx7.py::test_shared_submit_accepts_max_and_refuses_next_before_job_or_audit", ())],
    "accept": [(FORBIDDEN, ()), (EDGES, ())],
    "reject": [(FORBIDDEN, ()), (EDGES, ())],
    "start": [(FORBIDDEN, ()), (EDGES, ())],
    "complete": [(FORBIDDEN, ()), (EDGES, ()), (f"{HERE}::test_completion_writes_one_completion_audit_and_a_replay_adds_nothing", ())],
    "fail": [(FORBIDDEN, ()), (EDGES, ())],
    "collect": [(FORBIDDEN, ()), (EDGES, ()),
                ("tests/machines/test_cross_audit_session_scope_cx9_wp2.py::test_completed_job_collection_is_exact_for_every_fixed_role",
                 ('(403, "permission_denied")', "machine_service.collected")),
                ("tests/machines/test_switch_worker_policy_cx11b.py::test_pay_before_pickup_off_allows_handover_on_requires_settlement_without_erasing_debt", ()),
                (f"{HERE}::test_wrong_pickup_code_refuses_exactly_and_writes_nothing", ()),
                (f"{HERE}::test_collecting_a_job_never_changes_the_collectors_authority", ())],
    "cancel": [(FORBIDDEN, ())],
    "create_reprint": [(FORBIDDEN, ()), (f"{CENSUS}::test_reprint_worker_boundary_refuses_disabled_module_and_restores_same_parent", ())],
}


def test_every_exported_workflow_command_has_rule_proofs():
    from tests.machines.test_workflow_census_cx9_wp2r3a import POLICY, commands
    assert set(service.__all__) == set(COMMANDS), "A new exported machine-service command needs its Hard Rule proofs"
    assert set(service.__all__) - {"submit"} <= set(POLICY) and set(commands()) <= set(POLICY) | {"_requeue", "submit"}
    for name, proofs in COMMANDS.items():
        assert proofs, name
        for citation, oracles in proofs:
            assert_cited(citation, *oracles)


def _completed(w):
    row = job(w, member=w.member)
    service.accept(row, w.actor)
    service.start(row, w.actor, role_scope.EXEMPT, machine_id=w.machine.pk)
    return service.complete(row, w.actor, actual_minutes=3, consumptions=[])


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_wrong_pickup_code_refuses_exactly_and_writes_nothing(native):
    w = member_world(native)
    row = _completed(w)
    assert row.pickup_code
    before = snapshot()
    response = command(client_for(w.actor, w.space, native), "admin-machine-service-request-collect", "post",
                       [row.pk], {"pickup_code": "WRONG9", "collector_name": "Maker"})
    assert response.status_code == 400
    assert str(response.data["code"]) == "pickup_code"
    assert snapshot() == before
    row.refresh_from_db()
    assert (row.status, row.collected_by_id) == (MachineServiceRequest.Status.COMPLETED, None)


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_completion_writes_one_completion_audit_and_a_replay_adds_nothing(native):
    w = member_world(native)
    row = job(w, member=w.member)
    service.accept(row, w.actor)
    service.start(row, w.actor, role_scope.EXEMPT, machine_id=w.machine.pk)
    client = client_for(w.actor, w.space, native)
    first = command(client, "admin-machine-service-request-complete", "post", [row.pk], {"actual_minutes": 3})
    assert response_pair(first) == (200, None)
    assert AuditLog.objects.filter(action="machine_service.completed", target_id=str(row.pk)).count() == 1
    before = snapshot()
    replay = command(client, "admin-machine-service-request-complete", "post", [row.pk], {"actual_minutes": 3})
    assert response_pair(replay) == (409, "service_invalid_transition")
    assert snapshot() == before


def test_collecting_a_job_never_changes_the_collectors_authority():
    from tests.fixed_roles.helpers import staff_account
    w = member_world(False)
    row = _completed(w)
    collector = staff_account(w.space, "recon-collector", "handover")
    actions = sorted(value for name, value in vars(rbac.Action).items() if name.isupper() and isinstance(value, str))
    before = {action: rbac.can(collector, action, w.space.pk) for action in actions}
    member_before = {action: rbac.can(w.member, action, w.space.pk) for action in actions}
    assert before[rbac.Action.MANAGE_MACHINES] is False and member_before[rbac.Action.MANAGE_MACHINES] is False
    response = command(client_for(collector, w.space, False), "admin-machine-service-request-collect", "post",
                       [row.pk], {"collector_name": "Front desk"})
    assert response_pair(response) == (200, None)
    collector.refresh_from_db()
    assert {action: rbac.can(collector, action, w.space.pk) for action in actions} == before
    assert {action: rbac.can(w.member, action, w.space.pk) for action in actions} == member_before
