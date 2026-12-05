"""Round 7: staff machine-service cancel is a natural-state replay (no operation key).

services: apps/machines/service_workflow_cancel.py:95-96 - under the row lock a
request already CANCELLED is returned unchanged ("repeat calls return the result",
docstring line 81). The first cancel's state is the stored result: an identical
retry, or one with a different reason, answers the same cancelled request and
writes nothing (no second hold release, cost, audit or notification).
"""
import pytest

from apps.audit.models import AuditLog
from apps.machines import role_scope
from apps.machines.models import MachineServiceRequest
from apps.machines.service_workflow import start
from tests.census.effects_census_D02 import effects, unchanged
from tests.census.fixtures_census_D02 import no_network  # noqa: F401
from tests.machines.eta_helpers import approved, world
from tests.return_helpers import authenticated_client

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_machine_service, pytest.mark.area_audit]
CASES = {"apps.admin_api.views_machine_service_actions.MachineServiceCancelView:POST": ("waiting", "running")}


def _cancelled(state):
    w = world("d02-cancel-" + state)
    row = approved(w, 20, created=-5)
    if state == "running":
        start(row, w.staff, role_scope.EXEMPT, machine_id=w.machines[0].pk)
    client = authenticated_client(w.staff)
    url = f"/api/v1/admin/machine-service/requests/{row.pk}/cancel"
    audits = AuditLog.objects.count()
    first = client.post(url, {"reason": "Machine fault"}, format="json")
    assert first.status_code == 200, first.content
    stored = MachineServiceRequest.objects.get(pk=row.pk)
    assert (stored.status, stored.reason, stored.handled_by_id) == ("cancelled", "Machine fault", w.staff.pk)
    assert (first.data["id"], first.data["status"], first.data["eta"]) == (row.pk, "cancelled", None)
    assert AuditLog.objects.filter(action="machine_service.cancelled", target_id=str(row.pk)).count() == 1
    assert AuditLog.objects.count() > audits
    return client, url, first


@pytest.mark.parametrize("state", ["waiting", "running"])
def test_staff_cancel_retry_answers_the_cancelled_request_without_writing(state):
    client, url, first = _cancelled(state)
    before = effects()
    replay = client.post(url, {"reason": "Machine fault"}, format="json")
    assert (replay.status_code, replay.data) == (200, first.data)
    unchanged(before)


@pytest.mark.parametrize("state", ["waiting", "running"])
def test_staff_cancel_with_another_reason_keeps_the_first_cancellation(state):
    client, url, first = _cancelled(state)
    before = effects()
    changed = client.post(url, {"reason": "Changed my mind"}, format="json")
    assert (changed.status_code, changed.data) == (200, first.data)
    assert MachineServiceRequest.objects.values_list("reason", flat=True).get(pk=first.data["id"]) == "Machine fault"
    unchanged(before)
