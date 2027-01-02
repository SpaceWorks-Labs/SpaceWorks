"""FIX-W8-EVT: the member-route gate admits every genuine participant and refuses an unrelated account (decision 1204).

Events have no membership dependency, so the gate is "standing on this event" (any tie to the space, or a registration,
application, team seat or contributor role on it), never "member of the space" alone. A route that gates before the body
(help-collection POST) must answer an unrelated account 404 `not_found` and let each participant through to body
validation (400 `invalid_input`).
"""
import json
from uuid import uuid4

import pytest
from django.apps import apps
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.events.member_standing import has_event_standing
from tests.flows.evtr_world import World

pytestmark = pytest.mark.django_db


def _m(name):
    return apps.get_model("events", name)


def _outsider(name):
    """An active account with NO membership anywhere."""
    return User.objects.create_user(username=name, email=f"{name}@example.test", phone="1234567890",
                                    access_status=User.AccessStatus.ACTIVE)


def _participants(world):
    team = world.team()
    reg_only = _outsider("fw8e-reg")
    _m("EventRegistration").objects.create(event=world.event, member=reg_only, name="Reg", email="r@example.test",
                                           phone="1234567890")
    seat = _outsider("fw8e-seat")
    seat_app = _m("HackathonApplication").objects.create(event=world.event, member=seat)
    _m("HackathonTeamMember").objects.create(event=world.event, team=team, member=seat, application=seat_app,
                                             creator=world.borrower(), state="active")
    approved = _outsider("fw8e-approved")
    _m("EventRoleAssignment").objects.create(event=world.event, makerspace=world.a, member=approved, role="mentor",
                                             state="approved", approved_by=world.own)
    pending = _outsider("fw8e-pending")
    _m("EventRoleAssignment").objects.create(event=world.event, makerspace=world.a, member=pending, role="volunteer",
                                             state="submitted")
    applicant = _outsider("fw8e-applicant")
    return {"registration only": reg_only, "team seat": seat, "approved role": approved,
            "pending role application": pending, "applicant": applicant, "_app": seat_app}


def _post(user, world):
    client = APIClient()
    client.force_authenticate(user)
    op = str(uuid4())
    url = reverse("events-programme-member-help-collection",
                  kwargs={"makerspace_id": world.a.pk, "pk": world.event.pk})
    response = client.generic("POST", url, json.dumps({}), content_type="application/json", HTTP_IDEMPOTENCY_KEY=op)
    return response.status_code, response.data.get("code")


def test_every_kind_of_genuine_participant_has_standing_without_a_space_membership():
    world = World()
    people = _participants(world)
    _m("HackathonApplication").objects.create(event=world.event, member=people["applicant"])
    for label, user in people.items():
        if label == "_app":
            continue
        assert not user.makerspace_memberships.exists(), label
        assert has_event_standing(user, world.event), label
    assert has_event_standing(world.plain, world.event)  # a space member
    assert has_event_standing(world.borrower(), world.event)


def test_an_unrelated_account_has_no_standing_and_gets_the_missing_404():
    world = World()
    unrelated = _outsider("fw8e-unrelated")
    assert not has_event_standing(unrelated, world.event)
    assert not has_event_standing(world.foreign_member, world.event)  # a member of ANOTHER space
    assert _post(unrelated, world) == (404, "not_found")
    assert _post(world.foreign_member, world) == (404, "not_found")
    absent = APIClient()
    absent.force_authenticate(world.foreign_member)
    gone = reverse("events-programme-member-help-collection", kwargs={"makerspace_id": world.a.pk, "pk": 2147483647})
    assert absent.generic("POST", gone, "{}", content_type="application/json").status_code == 404


def test_every_genuine_participant_reaches_body_validation_on_a_gated_member_route():
    world = World()
    people = _participants(world)
    _m("HackathonApplication").objects.create(event=world.event, member=people["applicant"])
    for label, user in people.items():
        if label == "_app":
            continue
        assert _post(user, world)[0] != 404, label  # admitted: the empty body is then refused on its own merits
    assert _post(world.borrower(), world) [0] != 404
