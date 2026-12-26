"""backend-B01 F3: staff record a volunteer who did not come, after the shift has ended."""
import pytest

from apps.audit.models import AuditLog
from tests.events.route_helpers_cx11a_a3 import command, model, send
from tests.events.test_application_staff_routes_cx11a_a3 import credential_keys  # noqa: F401 - autouse fixture
from tests.events.test_event_state_shifts_evtgc import _move_shift, _world
from tests.modules.switch_matrix_object_helpers import response_pair

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]


@pytest.mark.parametrize("status", ["published", "completed"])
def test_staff_record_a_no_show_only_after_the_shift_ends(status):
    _space, client, _rows, event, signup, shift = _world(status)
    ids = {"pk": event.pk, "signup_id": signup.pk}
    approved = send(client, "admin-shift-signup-approve", ids, command(1))
    assert response_pair(approved) == (200, None), approved.data
    signup.refresh_from_db()

    def no_show():
        return send(client, "admin-shift-signup-no-show", ids, command(signup.version))

    _move_shift(shift, False)
    early = no_show()
    assert response_pair(early) == (409, "shift_not_ended"), early.data
    _move_shift(shift, True)
    detail = send(client, "admin-shifts-detail", {"pk": event.pk, "shift_id": shift.pk}, method="get")
    assert "no-show" in detail.data["signups"][0]["allowed_actions"]
    before = AuditLog.objects.count()
    done = no_show()
    assert AuditLog.objects.count() > before
    assert response_pair(done) == (200, None), done.data
    assert done.data["attendance"] == "no_show"
    assert model("EventShiftAttendance").objects.get(signup=signup).state == "no_show"
