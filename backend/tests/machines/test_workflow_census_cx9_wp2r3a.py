"""Discover audited workflow commands; test every forbidden model-status pair.

The independent policy below is the reviewed job contract, not _ALLOWED read
back from the product. A newly audited command needs a case before this passes.
"""
import ast
from importlib import import_module

import pytest

from apps.hardware_requests.exceptions import workflow_exception_handler
from apps.machines import role_scope
from apps.machines.models import MachineServiceRequest
from apps.machines.service_errors import ServiceInvalidTransition
from tests.bookings.census_support_cx9_wp2r3a import functions, sources
from tests.machines.member_support_cx11b_g2 import member_world
from tests.machines.test_cross_audit_job_conditions_cx9_wp2 import snapshot
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes

pytestmark = [pytest.mark.django_db, pytest.mark.area_machine_service]
POLICY = {
    "accept": {"pending"}, "reject": {"pending", "changes_requested", "quoted"},
    "start": {"accepted"}, "complete": {"in_progress"}, "fail": {"in_progress"},
    "close_failed": {"failed"},  # the job stays failed; its outcome leaves "staff decide"
    "collect": {"completed"}, "mark_uncollected": {"completed"},
    "cancel": {"pending", "changes_requested", "quoted", "accepted", "in_progress", "cancelled"},
    "create_reprint": {"failed", "completed", "collected"},
    "request_changes": {"pending", "quoted", "accepted"}, "resubmit": {"changes_requested"},
    "send_quote": {"pending", "quoted"}, "approve_quote": {"quoted"},
    "decline_quote": {"quoted"}, "promote_prepaid": {"quoted"},
    "reorder": {"accepted"}, "pin_urgent": {"pending", "accepted"},
    "assign_machine": {"pending", "accepted"},
}
EXEMPT = {
    "submit": "Creates a request; there is no source request status to transition from.",
    "_requeue": "Internal after-commit callback delegates to create_reprint; no public command.",
}


def commands():
    result = {}
    for module, (_path, tree) in sources().items():
        if not module.startswith("apps.machines.service_workflow"):
            continue
        for name, node in functions(tree):
            audited = any(isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
                and call.func.id == "_audit_transition" for call in ast.walk(node))
            if audited:
                assert name not in result, ("Duplicate command needs a distinct builder", name)
                result[name] = (module, name)
    return result


def arguments(name, w, row):
    actor = w.member if name in {"resubmit", "approve_quote", "decline_quote"} else w.actor
    positional = (row, actor)
    kwargs = {
        "reject": {"reason": "Cannot run"}, "start": {"machine_id": w.machine.pk},
        "complete": {"actual_minutes": 1, "consumptions": []},
        "fail": {"actual_minutes": 1, "consumptions": [], "reason": "Failed", "percent_complete": 0},
        "collect": {"collector_name": "Maker"}, "cancel": {"reason": "Changed plans"},
        "request_changes": {"code": "other", "message": "Please revise"},
        "resubmit": {"note": "Revised"}, "send_quote": {"estimated_minutes": 1},
        "approve_quote": {"digest": ""}, "reorder": {"position": 1},
        "pin_urgent": {"urgent": True, "reason": "Workshop"},
        "assign_machine": {"machine_id": w.machine.pk},
    }.get(name, {})
    if name == "start":
        positional += (role_scope.EXEMPT,)
    if name == "promote_prepaid":
        positional, kwargs = (row,), {"actor": actor}
    return positional, kwargs


def test_every_audited_command_has_a_status_policy_and_builder():
    found = commands()
    assert set(found) == set(POLICY) | set(EXEMPT)
    statuses = set(MachineServiceRequest.Status.values)
    for name, allowed in POLICY.items():
        assert allowed <= statuses, (name, allowed - statuses)
        assert allowed != statuses, (name, "No forbidden state cases")
    assert all(EXEMPT.values())


def test_every_discovered_command_refuses_every_forbidden_model_status_without_effect():
    w = member_world(False)
    found = commands()
    assert set(found) == set(POLICY) | set(EXEMPT)
    for status in MachineServiceRequest.Status.values:
        row = MachineServiceRequest.objects.create(makerspace=w.space, queue=w.queue,
            requester=w.member, member=w.member, title="Census status " + status, status=status)
        for name in sorted(set(found) - set(EXEMPT)):
            if status in POLICY[name]:
                continue
            module, symbol = found[name]
            command = getattr(import_module(module), symbol)
            args, kwargs = arguments(name, w, row)
            before = snapshot()
            with no_domain_writes():
                if name == "promote_prepaid":
                    assert command(*args, **kwargs) is None
                else:
                    with pytest.raises(ServiceInvalidTransition) as caught:
                        command(*args, **kwargs)
                    response = workflow_exception_handler(caught.value, {})
                    assert (response.status_code, str(response.data["code"])) == (409, "service_invalid_transition")
            assert snapshot() == before, (name, status)


@pytest.mark.parametrize("status", sorted(POLICY["create_reprint"]))
def test_reprint_worker_boundary_refuses_disabled_module_and_restores_same_parent(status):
    from django.core.cache import cache
    from apps.audit.models import AuditLog
    from apps.makerspaces.guards import SurfaceOff
    from apps.machines.service_workflow_actions import create_reprint
    w = member_world(False)
    row = MachineServiceRequest.objects.create(makerspace=w.space, queue=w.queue,
        requester=w.member, member=w.member, title="Retained reprint parent", status=status)
    modules = list(w.space.enabled_modules)
    w.space.enabled_modules = [key for key in modules if key != "machine_service"]
    w.space.save(update_fields=["enabled_modules"])
    cache.clear()
    before = snapshot()
    with pytest.raises(SurfaceOff) as caught:
        create_reprint(row, w.actor)
    assert (caught.value.status_code, str(caught.value.detail["code"]),
        str(caught.value.detail["module"])) == (404, "module_disabled", "machine_service")
    assert snapshot() == before
    w.space.enabled_modules = modules
    w.space.save(update_fields=["enabled_modules"])
    cache.clear()
    child = create_reprint(row, w.actor)
    assert (child.reprint_of_id, child.status, child.member_id) == (row.pk, "accepted", w.member.pk)
    assert MachineServiceRequest.objects.filter(reprint_of=row).count() == 1
    assert AuditLog.objects.filter(action="machine_service.reprint_created", target_id=str(child.pk)).count() == 1
