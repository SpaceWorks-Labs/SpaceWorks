"""EVT-GAP-D: the event-family edit routes of `matrix_events_7` in the states FLOW-EVENTS had not covered.

* `admin-event-series-detail` on a published, cancelled and completed series (draft is `test_flow_audit_events_fevt.py`).
* `admin-event-cancel` on a DRAFT event: the state machine has no draft -> cancelled edge.
* `events-programme-admin-shifts-detail` on an OPEN and on a CLOSED shift: a closed shift stays editable.
"""
import pytest
from django.urls import reverse

from apps.events.models import Event
from apps.events.models_series import EventSeries
from tests.events.collab_helpers import client_for
from tests.events.orders_helpers import make_staff
from tests.events.route_helpers_cx11a_a2 import audits, command, model, send
from tests.events.test_event_series import create_daily_series, make_manager
from tests.events.ticketing_helpers import event_space, open_event
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_world import world

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]


@pytest.mark.parametrize("status", ["published", "cancelled", "completed"])
def test_series_edit_applies_while_published_and_is_refused_once_terminal(status):
    space = event_space("evtgd-series-" + status)
    manager = make_manager(space)
    series, _occurrences = create_daily_series(space, manager)
    EventSeries.objects.filter(pk=series.pk).update(status=status)
    api = client_for(manager)
    url = reverse("admin-event-series-detail", kwargs={"pk": series.pk})
    title, capacity = series.title, series.capacity
    renamed = api.patch(url, {"title": "EVTGD renamed"}, format="json")
    resized = api.patch(url, {"capacity": 5}, format="json")
    series.refresh_from_db()
    if status == "published":
        assert (renamed.status_code, resized.status_code) == (200, 200), (renamed.data, resized.data)
        assert (series.title, series.capacity) == ("EVTGD renamed", 5)
        return
    for response in (renamed, resized):
        assert response_pair(response) == (409, "invalid_transition"), response.data
        assert response.data["detail"] == "Terminal series cannot be updated."
    assert (series.title, series.capacity) == (title, capacity)


def test_a_draft_event_cannot_be_cancelled():
    space = event_space("evtgd-draft-cancel")
    event = open_event(space)
    Event.objects.filter(pk=event.pk).update(status="draft")
    staff = make_staff(space, "evtgd-dc")
    response = client_for(staff).post(reverse("admin-event-cancel", kwargs={"pk": event.pk}), {}, format="json")
    assert response_pair(response) == (409, "invalid_transition"), response.data
    assert response.data["detail"] == "Cannot transition event from draft to cancelled."
    event.refresh_from_db()
    assert event.status == "draft"


@pytest.mark.parametrize("state", ["open", "closed"])
def test_a_shift_is_edited_once_whether_it_is_open_or_closed(state):
    space, client, _foreign, rows = world(False)
    shift, event, actor = rows["shift"], rows["event"], rows["role"].member
    type(shift).objects.filter(pk=shift.pk).update(state=state)
    shift.refresh_from_db()
    before = shift.version
    response = send(client, "admin-shifts-detail", {"pk": event.pk, "shift_id": shift.pk},
                    command(before, task="EVTGD edited"), "patch")
    assert response_pair(response) == (200, None), response.data
    shift.refresh_from_db()
    assert (shift.task, shift.state, shift.version, response.data["state"]) == ("EVTGD edited", state, before + 1, state)
    assert audits(space, actor, "event.programme.shift.save").filter(target_id=str(shift.pk)).count() == 1
