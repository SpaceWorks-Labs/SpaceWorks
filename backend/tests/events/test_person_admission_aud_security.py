"""aud-security F1 and P2-F1: staff name only people their event can see; every other id answers like a missing one."""
from uuid import uuid4

import pytest
from django.urls import reverse

from apps.events.contributions.models_crew import EventCrewMember
from apps.events.contributions.models_roles import EventRoleAssignment
from apps.events.models import EventCollaborator, EventRegistration
from tests.events.collab_helpers import client_for, make_staff
from tests.events.organization_audience_helpers import audience_fixture, direct, local
from tests.events.ticketing_helpers import account, event_space, open_event, signup

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]
MISSING = 99999999


def world():
    space = event_space("admission-host")
    space.enabled_features += ["events.crew", "events.volunteering"]
    space.save(update_fields=["enabled_features"])
    return space, make_staff(space), open_event(space)


def crew(client, event, member_id):
    return client.post(reverse("events-programme-admin-crew", args=[event.pk]), {"member_id": member_id}, format="json")


def register(client, event, member_id, **data):
    return client.post(reverse("admin-event-registration-list", args=[event.pk]),
                       {"member_id": member_id, **data}, format="json")


def propose(client, event, member_id):
    operation = str(uuid4())
    return client.post(reverse("events-programme-admin-roles-list", args=[event.pk]),
                       {"operation_id": operation, "expected_version": 0, "member_id": member_id, "role": "volunteer"},
                       format="json", HTTP_IDEMPOTENCY_KEY=operation)


@pytest.mark.parametrize("door", [crew, register, propose])
@pytest.mark.parametrize("audience", ["accounts", "invite"])
def test_a_member_of_another_space_answers_like_a_missing_account(door, audience, django_capture_on_commit_callbacks):
    _space, staff, event = world()
    type(event).objects.filter(pk=event.pk).update(registration_audience=audience)
    outsider = local(event_space("admission-other"), "admission-outsider")
    client = client_for(staff)
    with django_capture_on_commit_callbacks() as sent:
        real, missing = door(client, event, outsider.pk), door(client, event, MISSING)
    assert real.status_code == missing.status_code == 404
    assert real.content == missing.content
    assert outsider.email not in real.content.decode()
    assert not sent
    for model in (EventCrewMember, EventRegistration, EventRoleAssignment):
        assert not model.objects.filter(event=event).exists()


@pytest.mark.parametrize("door", [crew, register, propose])
def test_a_member_of_the_space_is_admitted(door):
    space, staff, event = world()
    response = door(client_for(staff), event, local(space).pk)
    assert response.status_code == 201, response.data


def test_someone_who_signed_up_can_join_the_crew_without_a_membership():
    _space, staff, event = world()
    person = account("admission-signed-up")
    assert signup(event, person).status_code == 201
    assert crew(client_for(staff), event, person.pk).status_code == 201


def test_a_co_host_member_may_only_be_proposed_for_a_role():
    _space, staff, event = world()
    partner = event_space("admission-partner")
    person = local(partner, "admission-partner-member")
    row = EventCollaborator.objects.create(event=event, makerspace=partner)
    client = client_for(staff)
    assert propose(client, event, person.pk).status_code == 404  # the partner has not accepted
    EventCollaborator.objects.filter(pk=row.pk).update(status="accepted")
    assert propose(client, event, person.pk).status_code == 201
    # The proposal is not the person's consent, so it opens neither a crew place nor a registration.
    assert crew(client, event, person.pk).status_code == 404
    assert register(client, event, person.pk).status_code == 404


def test_an_organization_member_is_registered_without_showing_staff_their_contact_details():
    _venue, organizations, _sources, event, manager = audience_fixture()
    person = direct(organizations[0])
    client = client_for(manager)
    refused = register(client, event, person.pk)
    assert refused.status_code == 400 and "email" in refused.data  # a phone is never needed
    assert person.email not in refused.content.decode() and person.phone not in refused.content.decode()
    accepted = register(client, event, person.pk, email="desk@example.test", phone="+15550199000")
    assert accepted.status_code == 201, accepted.data
    assert (accepted.data["email"], accepted.data["phone"]) == ("desk@example.test", "+15550199000")


def test_naming_a_person_twice_never_hands_over_their_contact_details():
    """R6: the first registration was made by staff, so it says nothing about what the person agreed to."""
    _venue, organizations, _sources, event, manager = audience_fixture()
    person = direct(organizations[0])
    host = event.makerspace
    host.enabled_features += ["events.crew", "events.volunteering"]
    host.save(update_fields=["enabled_features"])
    client = client_for(manager)
    first = register(client, event, person.pk, email="desk@example.test", phone="+15550199000")
    assert first.status_code == 201, first.data
    EventRegistration.objects.filter(pk=first.data["id"]).update(status="cancelled")
    again = register(client, event, person.pk)
    assert again.status_code == 400 and "email" in again.data
    added = crew(client, event, person.pk)
    assert added.status_code == 201, added.data
    row = EventRegistration.objects.get(event=event, member=person)
    assert row.is_crew and (row.email, row.phone) == ("desk@example.test", "+15550199000")
    for answer in (again, added):
        assert person.email not in answer.content.decode() and person.phone not in answer.content.decode()


def test_a_person_of_the_host_space_still_gets_their_own_contact_filled_in():
    space, staff, event = world()
    person = local(space)
    assert crew(client_for(staff), event, person.pk).status_code == 201
    assert EventRegistration.objects.get(event=event, member=person).email == person.email
