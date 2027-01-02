"""Decision 1454: disabled maintenance and stage review gates precede authority refusals."""
import pytest
from django.urls import reverse
from django.utils import timezone

from apps.maintenance.models import MaintenanceSchedule
from tests.events.route_support_cx11a_a4 import send
from tests.events.test_fix_events_2_admission_and_insights import _panel
from tests.fixed_roles.helpers import staff_account
from tests.maintenance.l16_helpers import switch, world as maintenance_world
from tests.modules.switch_matrix_object_helpers import client_for
from tests.modules.test_switch_matrix_objects_ev_support import no_domain_writes
from tests.modules.test_switch_matrix_objects_ev_world import world as events_world
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db

PERMISSION_DENIED = {"code": "permission_denied", "detail": "You do not have permission to perform this action."}


def test_machine_schedule_run_checks_capability_before_authority():
    w = maintenance_world("gate-order-1454")
    schedule = MaintenanceSchedule.objects.create(
        machine=w.machine, description="Mirror clean", interval_days=30, next_due=timezone.localdate(),
    )
    technician = authenticated_client(w.tech)
    booker = authenticated_client(staff_account(w.space, "gate-order-1454-booker", "booking_manager"))

    def run(client, pk=schedule.pk):
        return client.post(reverse("admin-machine-maintenance-run", args=[pk]), {"summary": "Cleaned"}, format="json")

    switch(w.space, off=("machines.maintenance",))
    with no_domain_writes():
        disabled = run(technician)
    assert (disabled.status_code, disabled.json()) == (404, {
        "code": "capability_disabled", "detail": "machines.maintenance is switched off for this makerspace.",
    })

    switch(w.space, on=("machines.maintenance",))
    with no_domain_writes():
        hidden = run(technician)
        missing = run(technician, 2147483647)
        denied = run(booker)
    assert (hidden.status_code, hidden.json()) == (missing.status_code, missing.json()) == (
        404, {"code": "not_found", "detail": "Not found."},
    )
    assert (denied.status_code, denied.json()) == (403, PERMISSION_DENIED)


def test_stage_review_submit_checks_feature_before_authority():
    space, reviewer, _, rows = events_world(False)
    stage, assignment = _panel(rows, rows["role"].member)
    non_panel = client_for(staff_account(space, "gate-order-1454-non-panel", "booking_manager"), space, False)
    route = "events-programme-admin-application-stage-review-submit"
    kwargs = {"pk": rows["event"].pk, "stage_id": stage.pk, "assignment_id": assignment.pk}
    body = {"scores": {"quality": 4}}

    switch(space, off=("events.application_stages",))
    with no_domain_writes():
        disabled_non_panel = send(non_panel, route, kwargs, body)
        disabled_reviewer = send(reviewer, route, kwargs, body)
    assert (disabled_non_panel.status_code, disabled_non_panel.json()) == (
        disabled_reviewer.status_code, disabled_reviewer.json(),
    ) == (404, {"code": "not_found", "detail": "Not found.", "fields": {}})

    switch(space, on=("events.application_stages",))
    with no_domain_writes():
        denied = send(non_panel, route, kwargs, body)
    assert (denied.status_code, denied.json()) == (403, {**PERMISSION_DENIED, "fields": {}})

    submitted = send(reviewer, route, kwargs, body)
    data = submitted.json()
    assert (submitted.status_code, data.get("code"), data["id"], data["state"], data["scores"]) == (
        200, None, assignment.pk, "submitted", {"quality": 4},
    )
