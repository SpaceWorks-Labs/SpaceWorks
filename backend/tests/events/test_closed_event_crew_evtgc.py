"""EVT-GAP-C: the staff crew routes on a CLOSED event (cancelled, completed, or already ended).

Live proof: `test_crew_routes_cx11a_a4.py`. The crew workflow is one of the few event-status-aware families
(`contributions/crew_workflow.py::_open`): ADDING someone and APPROVING a pending sign-up refuse with 409
`event_closed` once the event is not published or has ended, while declining, editing a label, reordering and removing
a live crew row stay open so staff can tidy the roster after the event (decision 1172).
"""
from datetime import timedelta

import pytest
from django.apps import apps
from django.utils import timezone

from tests.events.checkin_helpers import make_event, make_member
from tests.events.route_support_cx11a_a4 import audit, exact, send
from tests.modules.test_switch_matrix_objects_ev_world import world

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]
A = "events-programme-admin-"
CLOSINGS = ["cancelled", "completed", "ended"]


def _closed_crew_world(closing):
    space, staff, _foreign, _rows = world(False)
    event = make_event(space)
    Crew = apps.get_model("events", "EventCrewMember")
    names = ("evtgc-pending", "evtgc-decline", "evtgc-live", "evtgc-newcomer")
    pending, decline, live, newcomer = [make_member(space, username=n) for n in names]
    row = lambda member, state: Crew.objects.create(  # noqa: E731
        makerspace=space, event=event, member=member, state=state, crew_role="Desk")
    rows = {"pending": row(pending, "applied"), "decline": row(decline, "applied"), "live": row(live, "approved")}
    if closing == "ended":
        now = timezone.now()
        event.starts_at, event.ends_at = now - timedelta(hours=3), now - timedelta(hours=1)
        event.save(update_fields=["starts_at", "ends_at"])
    else:
        event.status = closing
        event.save(update_fields=["status"])
    return space, staff, event, rows, newcomer, Crew


@pytest.mark.parametrize("closing", CLOSINGS)
def test_adding_and_approving_crew_are_refused_event_closed_and_write_nothing(closing):
    space, staff, event, rows, newcomer, Crew = _closed_crew_world(closing)
    args = {"pk": event.pk}
    before = Crew.objects.filter(event=event).count()
    exact(send(staff, A + "crew", args, {"member_id": newcomer.pk, "crew_role": "Runner"}), 409, "event_closed")
    assert Crew.objects.filter(event=event).count() == before
    pending = rows["pending"]
    exact(send(staff, A + "crew-decide", {**args, "crew_id": pending.pk},
               {"approve": True, "expected_version": pending.version}), 409, "event_closed")
    pending.refresh_from_db()
    assert (pending.state, pending.registration_id, pending.version) == ("applied", None, 1)
    assert not apps.get_model("audit", "AuditLog").objects.filter(
        makerspace=space, action__in=["event.crew.approved", "event.crew.place_created"]).exists()


@pytest.mark.parametrize("closing", CLOSINGS)
def test_declining_editing_reordering_and_removing_crew_stay_open_on_a_closed_event(closing):
    space, staff, event, rows, _newcomer, _Crew = _closed_crew_world(closing)
    args = {"pk": event.pk}
    decline, live = rows["decline"], rows["live"]
    exact(send(staff, A + "crew-decide", {**args, "crew_id": decline.pk},
               {"approve": False, "expected_version": decline.version}))
    decline.refresh_from_db()
    assert (decline.state, decline.version) == ("declined", 2)
    audit(space, "event.crew.declined", decline)
    exact(send(staff, A + "crew-detail", {**args, "crew_id": live.pk},
               {"expected_version": live.version, "crew_role": "Front desk"}, "patch"))
    live.refresh_from_db()
    assert (live.crew_role, live.version) == ("Front desk", 2)
    audit(space, "event.crew.updated", live)
    ordered = exact(send(staff, A + "crew-reorder", args, {"ids": [live.pk]}))
    assert {r["id"]: r["position"] for r in ordered}[live.pk] == 1  # unnamed rows keep position 0
    audit(space, "event.crew.reordered", event)
    exact(send(staff, A + "crew-remove", {**args, "crew_id": live.pk}))
    live.refresh_from_db()
    assert (live.state, live.version) == ("removed", 3)
    audit(space, "event.crew.removed", live)


def test_adding_crew_to_a_live_event_creates_an_approved_row_and_a_free_place():
    space, staff, event, rows, newcomer, Crew = _closed_crew_world("cancelled")
    event.status = "published"  # the live twin of the refusals above
    event.save(update_fields=["status"])
    response = send(staff, A + "crew", {"pk": event.pk}, {"member_id": newcomer.pk, "crew_role": "Runner"})
    data = exact(response, 201)
    crew = Crew.objects.get(pk=data["id"])
    assert (crew.state, crew.member_id, crew.crew_role, crew.registration.is_crew, crew.registration.status) == (
        "approved", newcomer.pk, "Runner", True, "registered")
    audit(space, "event.crew.approved", crew)
    audit(space, "event.crew.place_created", crew)
