"""EVT-GAP-C2: staff role create (roles-list POST) and role edit (roles PATCH) by event state (decision 1172).

`management_workflow.save_role` reads the member, the posting and the row version, never `Event.status`, so a published,
a cancelled and a completed event write the same proposed assignment, the same `display_on_page` change and the same receipt.
Roles and tenancy cells of these routes are owned by lane EVT-ROLES.
"""
import pytest

from tests.events.checkin_helpers import make_member
from tests.events.route_helpers_cx11a_a3 import audit, command, model, send, staff_world
from tests.modules.switch_matrix_object_helpers import response_pair

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]
STATES = ["published", "cancelled", "completed"]


def _close(event, status):
    event.status = status
    event.save(update_fields=["status"])


@pytest.mark.parametrize("status", STATES)
def test_staff_role_create_applies_in_every_event_state(status):
    space, client, _foreign, rows = staff_world(False)
    event, posting = rows["event"], rows["posting"]
    newcomer = make_member(space, username=f"evtc2-newcomer-{status}")
    _close(event, status)
    response = send(client, "admin-roles-list", {"pk": event.pk},
                    command(0, member_id=newcomer.pk, role="volunteer", posting_id=posting.pk))
    assert response_pair(response) == (201, None), response.data
    row = model("EventRoleAssignment").objects.get(pk=response.data["id"])
    assert (row.event_id, row.member_id, row.role, row.posting_id, row.origin, row.state) == (
        event.pk, newcomer.pk, "volunteer", posting.pk, "staff", "proposed")
    assert audit(rows, "event.programme.role.save", row).count() == 1


@pytest.mark.parametrize("status", STATES)
def test_staff_role_edit_applies_in_every_event_state(status):
    space, client, _foreign, rows = staff_world(False)
    event, volunteer = rows["event"], rows["volunteer"]
    assert volunteer.display_on_page is False
    _close(event, status)
    response = send(client, "admin-roles", {"pk": event.pk, "assignment_id": volunteer.pk},
                    command(volunteer.version, display_on_page=True), "patch")
    assert response_pair(response) == (200, None), response.data
    volunteer.refresh_from_db()
    assert (volunteer.display_on_page, volunteer.version) == (True, 2)
    assert audit(rows, "event.programme.role.save", volunteer).count() == 1
