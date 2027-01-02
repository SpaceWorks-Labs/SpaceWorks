"""Real allowed machine-job edges restore after module-off and refuse exact replay."""
import pytest
from django.core.cache import cache

from apps.audit.models import AuditLog
from apps.machines import role_scope, service_workflow as service
from apps.machines.models import MachineServiceRequest
from apps.payments.models import Payment
from tests.machines.eta_helpers import job
from tests.machines.member_support_cx11b_g2 import member_world
from tests.machines.route_support_cx11b_g2 import command
from tests.machines.test_cross_audit_job_conditions_cx9_wp2 import payload, snapshot
from tests.modules.switch_matrix_object_helpers import client_for, response_pair
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes

pytestmark = [pytest.mark.django_db, pytest.mark.area_machine_service]
EDGES = [("accept", "accepted"), ("reject", "rejected"), ("start", "in_progress"),
    ("complete", "completed"), ("fail", "failed"), ("collect", "collected")]


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("verb,outcome", EDGES)
def test_allowed_job_edge_restores_after_module_off_with_one_audit_and_no_replay_writes(native, verb, outcome):
    w = member_world(native)
    row = job(w, member=w.member)
    if verb in {"start", "complete", "fail", "collect"}:
        service.accept(row, w.actor)
    if verb in {"complete", "fail", "collect"}:
        service.start(row, w.actor, role_scope.EXEMPT, machine_id=w.machine.pk)
    if verb == "collect":
        service.complete(row, w.actor, actual_minutes=1, consumptions=[])
    staff = client_for(w.actor, w.space, native)
    modules = list(w.space.enabled_modules)
    w.space.enabled_modules = [key for key in modules if key != "machine_service"]
    w.space.save(update_fields=["enabled_modules"])
    cache.clear()
    before = snapshot()
    with no_domain_writes():
        refused = command(staff, "admin-machine-service-request-" + verb, "post", [row.pk], payload(verb, w))
    assert response_pair(refused) == (404, "module_disabled")
    assert snapshot() == before
    w.space.enabled_modules = modules
    w.space.save(update_fields=["enabled_modules"])
    cache.clear()
    before_audits = set(AuditLog.objects.values_list("pk", flat=True))
    response = command(staff, "admin-machine-service-request-" + verb, "post", [row.pk], payload(verb, w))
    assert response_pair(response) == (200, None), response.data
    row.refresh_from_db()
    assert row.status == outcome
    action = "machine_service." + {"start": "started"}.get(verb, outcome)
    assert list(AuditLog.objects.exclude(pk__in=before_audits).filter(action=action,
        target_id=str(row.pk)).values_list("actor_id", flat=True)) == [w.actor.pk]
    assert Payment.objects.filter(makerspace=w.space).count() == 0
    if verb in {"complete", "collect"}:
        assert len(row.pickup_code) == 6
    if verb == "collect":
        assert (row.collected_by_id, row.collected_by_name) == (w.actor.pk, "Maker")
    before = snapshot()
    with no_domain_writes():
        replay = command(staff, "admin-machine-service-request-" + verb, "post", [row.pk], payload(verb, w))
    assert response_pair(replay) == (409, "service_invalid_transition")
    assert snapshot() == before
    assert AuditLog.objects.filter(action=action, target_id=str(row.pk)).count() == 1
    assert MachineServiceRequest.objects.filter(makerspace=w.space).count() == 1
