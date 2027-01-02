"""Ordinary private-event creation conceals unrelated/unconfirmed drop-ins."""
from uuid import uuid4

import pytest

from apps.events.contributions.models_shifts import EventShift
from tests.events.checkin_helpers import make_member, register
from tests.events.route_support_cx11a_a4 import send
from tests.events.test_member_event_concealment_r14_cx11a import NOT_FOUND, MISSING
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_domain_writes
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot, world

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("null_team", [False, True], ids=["omitted", "explicit-null"])
@pytest.mark.parametrize("status", ["unrelated", "pending_approval", "waitlisted", "rejected", "cancelled"])
@pytest.mark.parametrize("route", ["help-collection", "office-hours-booking-create"])
def test_private_drop_in_concealment_and_owner_switch_contract(native, null_team, status, route):
    space, _, _, rows = world(native)
    event, config, role = rows["event"], rows["config"], rows["role"]
    event.is_public = False
    event.save(update_fields=["is_public"])
    config.enabled = False
    config.save(update_fields=["enabled"])
    role.availability = [{"starts_at": event.starts_at.isoformat(), "ends_at": event.ends_at.isoformat()}]
    role.save(update_fields=["availability"])
    profile = rows["profile"]  # its own hours override the role's, and a booking needs the whole slot covered
    profile.availability = role.availability
    profile.save(update_fields=["availability"])
    slot = EventShift.objects.create(event=event, makerspace=space, posting=rows["posting"],
        mentor_assignment=role, kind="office_hours", task="Private slot", starts_at=event.starts_at,
        ends_at=event.ends_at, signup_deadline=event.starts_at)
    outsider = make_member(space, username="unconfirmed-drop-in")
    if status != "unrelated":
        register(event, outsider, status=status)
    # Both registered and attended owners are proven for every route, without
    # applications/contributor standing being added for the drop-in.
    registration = rows["registration"]
    registration.status = "attended" if null_team else "registered"
    registration.save(update_fields=["status"])
    owner = member_client(rows["membership"].user, native)
    unrelated = member_client(outsider, native)
    args = {"makerspace_id": space.pk, "pk": event.pk}
    body = {"operation_id": str(uuid4()), "expected_version": 0 if route == "help-collection" else slot.version}
    if route == "help-collection":
        body.update(type_key=rows["help_type"].key, summary="A private question")
    else:
        args["slot_id"] = slot.pk
    if null_team:
        body["team_id"] = None
    route = "events-programme-member-" + route
    created = send(owner, route, args, body)
    assert response_pair(created) == (201, None)
    reference = created.json()
    before = domain_snapshot()
    for key in ("events", "events.mentoring"):
        switched = None
        for enabled in (True, False, True):
            if not enabled:
                switched = disable(space, key)
            elif switched:
                restore(space, *switched)
            with no_domain_writes():
                concealed = send(unrelated, route, args, body)
                assert (concealed.status_code, concealed.json()) == (404, NOT_FOUND)
                for client in (unrelated, owner):
                    missing = send(client, route, {**args, "pk": MISSING}, body)
                    assert (missing.status_code, missing.json()) == (404, NOT_FOUND)
                own = send(owner, route, args, body)
            if enabled:
                assert response_pair(own) == (201, None)
                assert own.json() == reference
            else:
                kind = "module" if key == "events" else "feature"
                assert response_pair(own) == (404, kind + "_disabled")
                assert own.data[kind] == key
            assert domain_snapshot() == before
