"""MACH-FINISH: recording consumables on a job that is already over (the closed state), staff and member routes."""
import pytest

from apps.machines.models import MachineServiceRequest
from apps.machines.models_consumable_profiles import MachineTypeConsumable, ServiceRequestConsumableUsage
from tests.machines.eta_helpers import job
from tests.machines.member_support_cx11b_g2 import member_world
from tests.machines.route_support_cx11b_g2 import command
from tests.modules.switch_matrix_object_helpers import client_for

pytestmark = [pytest.mark.django_db, pytest.mark.area_machines, pytest.mark.area_machine_service]
ENTRIES = [{"key": "paper", "quantity": "2"}]
CLOSED = ["cancelled", "rejected", "completed", "failed"]


def _world(state):
    w = member_world(False)
    row = job(w, member=w.member, title="Consumable job")
    from apps.machines.service_workflow import accept
    row = accept(row, w.actor, estimated_minutes=5)
    MachineTypeConsumable.objects.create(makerspace=w.space, machine_type=w.kind, key="paper", name="Paper", unit="sheet",
                                         record_by=["staff", "member"], estimate_by="staff", required=True)
    row = MachineServiceRequest.objects.get(pk=row.pk)
    row.status = state
    row.save(update_fields=["status"])  # a queryset update of the status is refused: it is workflow-managed
    return w, row


@pytest.mark.parametrize("state", ["completed"])
def test_staff_record_actual_consumables_after_a_run_ended_and_the_row_is_staff_sourced(state):
    w, row = _world(state)
    response = command(client_for(w.actor, w.space, False), "admin-machine-job-consumables", "post",
                       [w.space.pk, row.pk], {"phase": "actual", "entries": ENTRIES})
    assert response.status_code == 200, (response.status_code, response.data)
    saved = ServiceRequestConsumableUsage.objects.get(service_request=row)
    assert (saved.key, str(saved.quantity), saved.phase, saved.source) == ("paper", "2.000", "actual", "staff")


# Decision 1229: staff refuse actuals on a job that never ran or failed, as the member route does.
@pytest.mark.parametrize("state", ["cancelled", "rejected", "failed"])
def test_staff_cannot_record_consumables_on_a_job_that_never_ran(state):
    w, row = _world(state)
    response = command(client_for(w.actor, w.space, False), "admin-machine-job-consumables", "post",
                       [w.space.pk, row.pk], {"phase": "actual", "entries": ENTRIES})
    assert (response.status_code, response.data.get("code")) == (409, "service_invalid_transition"), (
        response.status_code, response.data)
    assert not ServiceRequestConsumableUsage.objects.filter(service_request=row).exists()


def test_the_member_may_still_report_use_on_a_completed_job_and_it_is_member_sourced():
    w, row = _world("completed")
    response = command(w.client, "member-machine-job-consumables", "post", [row.pk], ENTRIES)
    assert response.status_code == 200, (response.status_code, response.data)
    saved = ServiceRequestConsumableUsage.objects.get(service_request=row)
    # Decision 2193: a member's report is a claim until staff record the actual.
    assert (saved.key, str(saved.quantity), saved.phase, saved.source) == ("paper", "2.000", "claim", "member")


@pytest.mark.parametrize("state", ["cancelled", "rejected", "failed"])
def test_the_member_cannot_record_consumables_on_a_job_that_never_ran_or_failed(state):
    w, row = _world(state)
    response = command(w.client, "member-machine-job-consumables", "post", [row.pk], ENTRIES)
    code = str(response.data.get("code")) if isinstance(response.data, dict) else None
    assert (response.status_code, code) == (400, "job_not_running"), (response.status_code, response.data)
    assert not ServiceRequestConsumableUsage.objects.filter(service_request=row).exists()
