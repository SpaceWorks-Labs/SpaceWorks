"""EVT-FINISH tenancy cells and the crew-signup closed state (decisions 506, 625, 733, 1204, 1215, 1224, 1228).

Each tenancy proof has a HOME CONTROL (rule 1215): the route answers the home object to its own authorized caller with a
non-404, and the same route answers a foreign caller exactly like a missing id (same status, same code, same body).
Observed on the real routes (efin-6):
* door card scan: home manager 200; another space's manager 404 `not_found` for the real event and for a missing id alike;
* certificate reissue: a home revoke then reissue 200; another space's manager 404 for the real certificate and a missing id;
* member feedback: the registered member 201; an unrelated account 404 `not_found` for the real registration and a missing id;
* public feedback: an unknown space slug 404 `not_found` for a real token and for a missing token alike;
* crew signup (closed state, the old cell cited only switch-off tests): a published event takes the signup (201); a completed or
  cancelled event answers 404 `not_found` and writes no crew row.
"""
from uuid import uuid4

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db(transaction=True)
MISSING = 2147483647


def _same(real, missing):
    assert (real.status_code, real.data["code"]) == (404, "not_found"), real.data
    assert (missing.status_code, missing.data["code"]) == (404, "not_found"), missing.data
    assert real.content == missing.content


def test_card_scan_answers_a_foreign_manager_exactly_like_a_missing_event():
    from apps.card_designs import designs, resolution, tokens
    from apps.events import id_cards
    from apps.events.models import EventIdCard
    from tests.l3_local.helpers import client, manager
    from tests.l3_local.test_event_cards import _event, _registration
    space, event = _event("efin-cs-home")
    other, _other_event = _event("efin-cs-other")
    home, foreign = manager(space), manager(other)
    _user, registration = _registration(space, event)
    designs.publish(home, resolution.get_or_create(space, "event_card", event=event)[0])
    id_cards.reconcile_event(event.pk)
    payload = tokens.url(tokens.live("event_card", EventIdCard.objects.get(registration=registration)).token)
    scan = "/api/v1/admin/events/{}/check-in/card-scan"
    control = client(home).post(scan.format(event.pk), {"payload": payload}, format="json")
    assert control.status_code == 200 and control.json()["registrations"][0]["registration_id"] == registration.pk
    real = client(foreign).post(scan.format(event.pk), {"payload": payload}, format="json")
    absent = client(foreign).post(scan.format(MISSING), {"payload": payload}, format="json")
    for response in (real, absent):
        assert (response.status_code, response.json()["code"]) == (404, "not_found"), response.content
    assert real.content == absent.content


def test_certificate_reissue_answers_a_foreign_manager_exactly_like_a_missing_certificate():
    from tests.events.checkin_helpers import make_space, make_staff
    from tests.events.test_event_state_certificates_evtgc import _world
    from tests.idcards_best.certs.helpers import issue
    _space, event, _staff, home, _attendee, registration = _world("efin-ri-home", "published")
    cert = issue(event, "registration", registration.pk)
    foreign = APIClient()
    foreign.force_authenticate(make_staff(make_space("efin-ri-other")))
    event.refresh_from_db()
    revoked = home.post(reverse("admin-event-certificate-revoke", kwargs={"pk": cert.pk}),
                        {"operation_id": str(uuid4()), "expected_version": event.version, "reason": "staff_revoked"}, format="json")
    assert revoked.status_code == 200, revoked.data
    body = {}  # the pk-addressed route takes no command fields
    control = home.post(reverse("admin-event-certificate-reissue", kwargs={"pk": cert.pk}), body, format="json")
    assert (control.status_code, control.data["status"], control.data["revision"]) == (201, "pending", 2), control.data
    real = foreign.post(reverse("admin-event-certificate-reissue", kwargs={"pk": cert.pk}), body, format="json")
    absent = foreign.post(reverse("admin-event-certificate-reissue", kwargs={"pk": MISSING}), body, format="json")
    for response in (real, absent):
        assert (response.status_code, response.data["code"]) == (404, "not_found")
    assert real.data["detail"] == absent.data["detail"]


def _identified(slug):
    from apps.events.services_feedback import configure_survey
    from tests.events.collab_helpers import make_member
    from tests.l2_local.helpers import off
    from tests.l2_local.test_anonymous_feedback import QUESTIONS, finished, opened
    space, staff, member, event = finished(slug)
    off(space, "events.anonymous_feedback")
    opened(configure_survey(event, actor=staff, title="T", questions=QUESTIONS, anonymous=False))
    make_member(space, user=member)
    return space, member, event


def test_member_feedback_answers_an_unrelated_account_exactly_like_a_missing_registration():
    from apps.events.models import EventRegistration
    from tests.events.collab_helpers import client_for
    from tests.events.ticketing_helpers import account
    space, member, event = _identified("efin-ft")
    registration = EventRegistration.objects.get(event=event, member=member)
    outsider = client_for(account("efin-ft-outsider"))
    answers = {"answers": {"q1": "Good"}}
    url = "member-event-feedback"
    real = outsider.post(reverse(url, kwargs={"makerspace_id": space.pk, "pk": registration.pk}), answers, format="json")
    absent = outsider.post(reverse(url, kwargs={"makerspace_id": space.pk, "pk": MISSING}), answers, format="json")
    _same(real, absent)
    control = client_for(member).post(reverse(url, kwargs={"makerspace_id": space.pk, "pk": registration.pk}), answers, format="json")
    assert control.status_code == 201, control.data


def test_public_feedback_answers_a_wrong_space_slug_exactly_like_a_missing_token():
    from tests.events.collab_helpers import client_for
    from tests.events.ticketing_helpers import account
    space, member, event = _identified("efin-fp")
    answers = {"answers": {"q1": "Good"}}
    control = client_for(member).post(reverse("public-event-feedback", kwargs={
        "makerspace_slug": space.slug, "public_token": event.public_token}), answers, format="json")
    assert control.status_code == 201, control.data
    outsider = client_for(account("efin-fp-outsider"))
    real = outsider.post(reverse("public-event-feedback", kwargs={
        "makerspace_slug": "no-such-space", "public_token": event.public_token}), answers, format="json")
    absent = outsider.post(reverse("public-event-feedback", kwargs={
        "makerspace_slug": "no-such-space", "public_token": uuid4()}), answers, format="json")
    _same(real, absent)


@pytest.mark.parametrize("status", ["published", "completed", "cancelled"])
def test_crew_signup_is_taken_only_while_the_event_is_open(status):
    from apps.events.models import Event, EventCrewMember, EventParticipationSettings
    from tests.events.collab_helpers import client_for, make_member
    from tests.l21a_local.test_crew_and_lists import world
    space, event, _staff = world("efin-crew-" + status, "events.crew")
    EventParticipationSettings.objects.create(makerspace=space, event=event, crew_signup_open=True,
                                              crew_approval_required=False)
    member = make_member(space, "efin-crew-m")
    Event.objects.filter(pk=event.pk).update(status=status)
    response = client_for(member).post(reverse("events-programme-member-crew-signup", kwargs={"pk": event.pk}),
                                       {"crew_role": "AV", "dietary": ""}, format="json")
    if status == "published":
        assert response.status_code == 201, response.data
        assert EventCrewMember.objects.filter(event=event, state="approved").count() == 1
    else:
        assert (response.status_code, response.data["code"]) == (404, "not_found"), response.data
        assert not EventCrewMember.objects.filter(event=event).exists()
