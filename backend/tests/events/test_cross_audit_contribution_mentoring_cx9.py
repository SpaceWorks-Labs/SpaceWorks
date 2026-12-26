"""547.4/B02: private Mentor Desk collections conceal before switch disclosure."""
from uuid import uuid4

import pytest

from tests.events.checkin_helpers import make_event, make_member, register
from tests.events.programme.mentoring.helpers import led_team
from tests.events.route_helpers_cx11a_a3 import model, send
from tests.events.test_member_event_concealment_r14_cx11a import MISSING, NOT_FOUND
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_domain_writes
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot, world

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]
ROUTES = ("member-help-collection", "member-office-hours-list", "member-office-hours-booking-list")
UNCONFIRMED = ("pending_approval", "waitlisted", "rejected", "cancelled")
EMPTY = {"count": 0, "next": None, "previous": None, "results": []}


def switch_states(space):
    """Independent and simultaneous owning switches, each on/off/restored."""
    for keys in (("events",), ("events.mentoring",), ("events", "events.mentoring")):
        yield None
        switched = [disable(space, key) for key in keys]
        try:
            kind = "module" if keys[0] == "events" else "feature"
            yield kind, keys[0]
        finally:
            for setting in reversed(switched):
                restore(space, *setting)
        yield None


def collection_world(native, status="registered", *, public=False):
    space = live_space("cx9-private-mentor-reads", MODULE_KEYS)
    event = make_event(space, is_public=public)
    owner = make_member(space, username="confirmed")
    register(event, owner, status=status)
    mentor = make_member(space, username="mentor")
    assignment = model("EventRoleAssignment").objects.create(event=event, makerspace=space,
        member=mentor, role="mentor", state="approved")
    posting = model("EventRolePosting").objects.create(event=event, makerspace=space,
        role="mentor", title="Private office hours", opens_at=event.starts_at, closes_at=event.ends_at)
    slot = model("EventShift").objects.create(event=event, makerspace=space, posting=posting,
        mentor_assignment=assignment, kind="office_hours", task="Private slot",
        starts_at=event.starts_at, ends_at=event.ends_at, signup_deadline=event.starts_at)
    topic = model("EventHelpType").objects.create(event=event, makerspace=space,
        key="private", label="Private help")
    help_ = model("EventHelpRequest").objects.create(event=event, makerspace=space,
        type=topic, raised_by=owner, origin="attendee", summary="Private question",
        exclusive_until=event.starts_at, expires_at=event.ends_at)
    booking = model("OfficeHoursBooking").objects.create(event=event, makerspace=space,
        slot=slot, booked_by=owner, mentor_assignment=assignment, operation_uuid=uuid4())
    # Another attendee's help/booking must never enter the owner's collections.
    model("EventHelpRequest").objects.create(event=event, makerspace=space,
        type=topic, raised_by=mentor, origin="attendee", summary="Other question",
        exclusive_until=event.starts_at, expires_at=event.ends_at)
    model("OfficeHoursBooking").objects.create(event=event, makerspace=space,
        slot=slot, booked_by=mentor, mentor_assignment=assignment, operation_uuid=uuid4())
    assert not model("HackathonConfig").objects.filter(event=event).exists()
    assert not model("HackathonApplication").objects.filter(event=event, member=owner).exists()
    assert not model("EventRoleAssignment").objects.filter(event=event, member=owner).exists()
    assert not model("HackathonTeamMember").objects.filter(event=event, member=owner).exists()
    return space, event, owner, member_client(owner, native), (help_, slot, booking)


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("status", ["registered", "attended"])
@pytest.mark.parametrize("route", ROUTES)
def test_private_collections_pair_unrelated_and_unconfirmed_with_missing_event(native, status, route):
    space, event, owner, client, retained = collection_world(native, status)
    outsiders = []
    for state in ("unrelated", *UNCONFIRMED):
        actor = make_member(space, username=state)
        if state != "unrelated":
            register(event, actor, status=state)
        outsiders.append((state, member_client(actor, native)))
    kwargs = {"makerspace_id": space.pk, "pk": event.pk}
    missing_kwargs = {**kwargs, "pk": MISSING}
    expected_id = retained[ROUTES.index(route)].pk
    before, original = domain_snapshot(), None

    for disabled in switch_states(space):
        with no_domain_writes():
            own = send(client, route, kwargs, method="get")
            if disabled is None:
                assert response_pair(own) == (200, None)
                assert (own.data["count"], [row["id"] for row in own.data["results"]]) == (1, [expected_id])
                if route == "member-help-collection":
                    assert (own.data["results"][0]["team_id"], own.data["results"][0]["origin"]) == (None, "attendee")
                elif route == "member-office-hours-booking-list":
                    slot = retained[1]
                    assert own.json() == {**EMPTY, "count": 1, "results": [{"id": retained[2].pk,
                        "event_id": event.pk, "timezone_name": event.timezone_name, "version": 1, "allowed_actions": ["cancel"],
                        "state": "booked", "slot_id": slot.pk, "team_id": None, "slot_task": slot.task,
                        "slot_starts_at": slot.starts_at.isoformat().replace("+00:00", "Z"),
                        "slot_ends_at": slot.ends_at.isoformat().replace("+00:00", "Z")}]}
                if original is None:
                    original = own.json()
                assert own.json() == original
            else:
                kind, key = disabled
                assert response_pair(own) == (404, kind + "_disabled")
                assert own.data[kind] == key
            missing_owner = send(client, route, missing_kwargs, method="get")
            assert (missing_owner.status_code, missing_owner.json()) == (404, NOT_FOUND)
            for state, outsider in outsiders:
                concealed = send(outsider, route, kwargs, method="get")
                missing = send(outsider, route, missing_kwargs, method="get")
                assert response_pair(concealed) == (404, "not_found"), (state, disabled, route)
                assert response_pair(missing) == (404, "not_found")
                assert (concealed.status_code, concealed.json()) == (404, NOT_FOUND)
                assert (missing.status_code, missing.json()) == (concealed.status_code, concealed.json())
                assert concealed.content == missing.content == missing_owner.content
        assert domain_snapshot() == before
    registration = model("EventRegistration").objects.get(event=event, member=owner)
    assert (registration.member_id, registration.status) == (owner.pk, status)


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("route", ROUTES)
def test_team_contributor_and_authority_keep_payloads_and_decided_errors(native, route):
    space, authority, _, rows = world(native)
    event = rows["event"]
    event.is_public = False
    event.save(update_fields=["is_public"])
    member = rows["membership"].user
    application = model("HackathonApplication").objects.get(event=event, member=member)
    application.state, application.registration = "confirmed", rows["registration"]
    application.save(update_fields=["state", "registration"])
    rows["team"].state = "locked"
    rows["team"].save(update_fields=["state"])
    slot = rows["shift"]
    slot.kind, slot.mentor_assignment = "office_hours", rows["role"]
    slot.save(update_fields=["kind", "mentor_assignment"])
    booking = model("OfficeHoursBooking").objects.create(event=event, makerspace=space,
        slot=slot, team=rows["team"], booked_by=member, mentor_assignment=rows["role"], operation_uuid=uuid4())
    # Team metadata alone proves standing, even before its draft application is confirmed.
    team_only = make_member(space, username="team-only")
    led_team(event, team_only, "Unconfirmed team")
    assert not model("EventRegistration").objects.filter(event=event, member=team_only).exists()
    assert not model("EventRoleAssignment").objects.filter(event=event, member=team_only).exists()
    # A contributor has metadata standing but still needs a team to use hackathon slots.
    contributors = []
    for state in ("applied", "approved"):
        actor = make_member(space, username="contributor-" + state)
        model("EventRoleAssignment").objects.create(event=event, makerspace=space,
            member=actor, role="volunteer", state=state)
        contributors.append((state, member_client(actor, native)))
    clients = [("team", member_client(member, native)), ("team-only", member_client(team_only, native)),
               *contributors, ("authority", authority)]
    expected_id = {ROUTES[0]: rows["help"].pk, ROUTES[1]: slot.pk, ROUTES[2]: booking.pk}[route]
    kwargs = {"makerspace_id": space.pk, "pk": event.pk}
    before, original = domain_snapshot(), {}
    for disabled in switch_states(space):
        with no_domain_writes():
            for standing, client in clients:
                response = send(client, route, kwargs, method="get")
                if disabled:
                    kind, key = disabled
                    assert response_pair(response) == (404, kind + "_disabled"), standing
                    assert response.data[kind] == key
                elif standing != "team" and route == "member-office-hours-list":
                    expected = (409, "team_ineligible") if standing == "team-only" else (400, "team_required")
                    assert response_pair(response) == expected, standing
                else:
                    assert response_pair(response) == (200, None), standing
                    if standing == "team":
                        assert (response.data["count"], [row["id"] for row in response.data["results"]]) == (1, [expected_id])
                    else:
                        assert response.json() == EMPTY
                    original.setdefault(standing, response.json())
                    assert response.json() == original[standing]
        assert domain_snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("route", ROUTES)
def test_public_collection_discovery_contract_is_preserved(native, route):
    space, event, _, _, _ = collection_world(native, public=True)
    client = member_client(make_member(space, username="public-reader"), native)
    kwargs = {"makerspace_id": space.pk, "pk": event.pk}
    before = domain_snapshot()
    for disabled in switch_states(space):
        with no_domain_writes():
            response = send(client, route, kwargs, method="get")
        if disabled:
            kind, key = disabled
            assert response_pair(response) == (404, kind + "_disabled")
            assert response.data[kind] == key
        elif route == "member-office-hours-list":
            assert response_pair(response) == (403, "registration_required")
        else:
            assert response_pair(response) == (200, None)
            assert response.json() == EMPTY
        assert domain_snapshot() == before
