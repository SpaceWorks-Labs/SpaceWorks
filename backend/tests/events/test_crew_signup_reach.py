"""aud-security-3 LES-F1: the crew link carries a guessable event number, so it answers only people the event reaches."""
import pytest
from django.urls import reverse

from apps.events.models import EventCrewMember, EventParticipationSettings
from tests.events.collab_helpers import client_for, make_member
from tests.events.ticketing_helpers import account, event_space, open_event

pytestmark = pytest.mark.django_db
SIGNUP, WITHDRAW = "events-programme-member-crew-signup", "events-programme-member-crew-withdraw"


def _crew_event(slug, audience):
    space = event_space(slug)
    space.enabled_features = sorted({*space.enabled_features, "events.crew"})
    space.save()
    event = open_event(space, audience)
    EventParticipationSettings.objects.create(makerspace=space, event=event, crew_signup_open=True,
                                              crew_approval_required=True)
    return space, event


def _post(user, pk, name=SIGNUP):
    return client_for(user).post(reverse(name, kwargs={"pk": pk}), {"crew_role": "Door"}, format="json")


def test_a_stranger_gets_the_missing_event_answer_and_no_row():
    _space, event = _crew_event("crew-reach-members", "members")
    stranger = account("crew-reach-stranger")
    refused, missing = _post(stranger, event.pk), _post(stranger, 99999999)
    assert refused.status_code == missing.status_code == 404
    assert refused.content == missing.content
    read = client_for(stranger).get(reverse(SIGNUP, kwargs={"pk": event.pk}))
    assert (read.status_code, read.content) == (404, missing.content)
    assert not EventCrewMember.objects.filter(event=event).exists()


def test_a_member_and_anyone_who_could_register_still_sign_up():
    space, closed = _crew_event("crew-reach-member", "members")
    assert _post(make_member(space, "crew-reach-m"), closed.pk).status_code == 201
    _space, public = _crew_event("crew-reach-open", "accounts")
    assert _post(account("crew-reach-anyone"), public.pk).status_code == 201


def test_someone_on_the_crew_can_still_read_and_withdraw_after_the_audience_narrows():
    _space, event = _crew_event("crew-reach-narrow", "accounts")
    helper = account("crew-reach-helper")
    assert _post(helper, event.pk).status_code == 201
    type(event).objects.filter(pk=event.pk).update(registration_audience="members")
    assert client_for(helper).get(reverse(SIGNUP, kwargs={"pk": event.pk})).status_code == 200
    assert _post(helper, event.pk, WITHDRAW).status_code == 200


def test_a_paused_space_answers_like_a_missing_event():
    space, event = _crew_event("crew-reach-paused", "accounts")
    person = account("crew-reach-paused-person")
    type(space).objects.filter(pk=space.pk).update(lifecycle_state=space.LifecycleState.SUSPENDED)
    refused, missing = _post(person, event.pk), _post(person, 99999999)
    assert (refused.status_code, refused.content) == (404, missing.content)
