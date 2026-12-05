"""EVT-FINISH-2 tenancy cells for the member surfaces of the events programme (decisions 506, 733, 1204, 1215, 1232).

Each proof has a HOME CONTROL (rule 1215): the route answers its own authorized caller with a non-404 success, and a foreign or
unrelated caller answers exactly like a missing id (same status, same code, same body), with nothing written.
* certificate approve / holder name: another member of the same space with the REAL id == a missing id (404 `not_found`).
* presentation PATCH: an account with no standing on the event == a missing event (404); the registered member succeeds on a
  published, a completed and a cancelled event (the owner policy reads the registration, never the event status).
* collaborative register: a member of an uninvited space == a missing event (404); an invited partner's member registers (201).
* event calendar link POST: a member of another space answers a real and a missing space id alike (403 `permission_denied`).
"""
from uuid import uuid4

import pytest
from django.urls import reverse

from apps.events.models import Event, EventCollaborator, EventRegistration, MemberCalendarFeed
from apps.events.profile_photos.models import EventMemberCard, EventMemberPresentation
from tests.events.collab_helpers import client_for, collaborate, make_event, make_member, make_space
from tests.modules.switch_matrix_object_helpers import response_pair

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]
MISSING = 2147483647


def _same(real, missing, expected):
    assert response_pair(real) == response_pair(missing) == expected, (real.data, missing.data)
    assert real.content == missing.content


def test_certificate_approval_answers_another_member_exactly_like_a_missing_signatory():
    from apps.events.certificates.signatory_commands import pending_for, save_signatory, set_approval_required
    from apps.events.services_certificate_templates import save_template
    from tests.events.checkin_helpers import make_member as space_member
    from tests.idcards_best.certs.test_c4_signatories import _world, signed_document
    space, event, staff, director = _world("ef2-appr")
    save_signatory(event, actor=staff, slot=1, name="Dr Director", title="Director", member_id=director.pk)
    set_approval_required(event, actor=staff, required=True)
    revision = save_template(event, actor=staff, parameters=signed_document())
    signatory_id = pending_for(director, space.pk)[0]["signatory_id"]
    body = {"template_revision_id": revision.pk}
    stranger = client_for(space_member(space, "ef2-appr-stranger"))

    def url(signatory):
        return reverse("events-programme-member-certificate-approve",
                       kwargs={"makerspace_id": space.pk, "signatory_id": signatory})
    real = stranger.post(url(signatory_id), body, format="json")
    missing = stranger.post(url(MISSING), body, format="json")
    _same(real, missing, (404, "not_found"))
    assert pending_for(director, space.pk)[0]["approved"] is False
    home = client_for(director).post(url(signatory_id), body, format="json")
    assert home.status_code == 200, home.data
    assert pending_for(director, space.pk)[0]["approved"] is True


def test_holder_name_answers_another_member_exactly_like_a_missing_certificate():
    from tests.events.checkin_helpers import make_member as space_member
    from tests.idcards_best.certs.test_c7_c10_outputs import _rendered
    space, _event, member, row = _rendered("ef2-holder")
    stranger = client_for(space_member(space, "ef2-holder-stranger"))

    def url(pk):
        return reverse("events-programme-member-certificate-holder-name", kwargs={"makerspace_id": space.pk, "pk": pk})
    real = stranger.post(url(row.pk), {"show": True}, format="json")
    missing = stranger.post(url(MISSING), {"show": True}, format="json")
    _same(real, missing, (404, "not_found"))
    row.refresh_from_db()
    assert row.holder_name_public is False
    home = client_for(member).post(url(row.pk), {"show": True}, format="json")
    assert home.status_code == 200 and home.data["holder_name_public"] is True, home.data


def _presentation_body():
    return {"operation_id": str(uuid4()), "expected_version": 0, "profile_id": None, "membership_id": None,
            "source_revision": None, "print_photo_consent": False, "public_card_consent": False,
            "public_card_scopes": []}


def _presentation_world(slug):
    from tests.events.ticketing_helpers import account
    from tests.l2_local.test_anonymous_feedback import finished
    space, _staff, member, event = finished(slug)
    make_member(space, user=member)
    return space, event, member, account(slug + "-stranger")


@pytest.mark.parametrize("status", ["published", "completed", "cancelled"])
def test_a_registered_member_saves_a_presentation_in_every_event_state(status):
    space, event, member, _stranger = _presentation_world("ef2-pres-" + status)
    Event.objects.filter(pk=event.pk).update(status=status)
    url = reverse("events-programme-member-presentation-detail", kwargs={"makerspace_id": space.pk, "pk": event.pk})
    response = client_for(member).patch(url, _presentation_body(), format="json")
    assert response.status_code == 200, response.data
    assert (response.data["version"], response.data["profile_id"]) == (1, None)
    assert EventMemberPresentation.objects.get(event=event, member=member).version == 1
    assert Event.objects.get(pk=event.pk).status == status


def test_a_presentation_answers_an_account_without_standing_exactly_like_a_missing_event():
    space, event, member, stranger = _presentation_world("ef2-pres-t")

    def url(pk):
        return reverse("events-programme-member-presentation-detail", kwargs={"makerspace_id": space.pk, "pk": pk})
    real = client_for(stranger).patch(url(event.pk), _presentation_body(), format="json")
    missing = client_for(stranger).patch(url(MISSING), _presentation_body(), format="json")
    _same(real, missing, (404, "not_found"))
    assert not EventMemberPresentation.objects.exists()
    home = client_for(member).patch(url(event.pk), _presentation_body(), format="json")
    assert home.status_code == 200, home.data
    assert EventMemberPresentation.objects.filter(event=event, member=member).count() == 1
    assert not EventMemberCard.objects.exists()


def test_collaborative_registration_answers_an_uninvited_space_exactly_like_a_missing_event():
    host, partner, outsider = make_space("ef2-host"), make_space("ef2-partner"), make_space("ef2-outsider")
    event = make_event(host, is_public=False)
    collaborate(event, partner, status=EventCollaborator.Status.ACCEPTED)
    stranger, guest = make_member(outsider, "stranger"), make_member(partner, "guest")

    def url(space, pk):
        return reverse("member-collaborative-event-register", kwargs={"makerspace_id": space.pk, "pk": pk})
    real = client_for(stranger).post(url(outsider, event.pk), {}, format="json")
    missing = client_for(stranger).post(url(outsider, MISSING), {}, format="json")
    _same(real, missing, (404, "not_found"))
    assert not EventRegistration.objects.exists()
    home = client_for(guest).post(url(partner, event.pk), {}, format="json")
    assert home.status_code == 201, home.data
    assert EventRegistration.objects.get().member_id == guest.pk


def test_event_calendar_link_issue_answers_another_space_exactly_like_a_missing_space():
    from tests.events.checkin_helpers import client_for as checkin_client, make_member as space_member
    from tests.events.checkin_helpers import make_space as checkin_space
    home, other = checkin_space("ef2-feed-home"), checkin_space("ef2-feed-other")
    owner, outsider = space_member(home, "ef2-feed-owner"), space_member(other, "ef2-feed-outsider")

    def url(space_id):
        return reverse("member-event-calendar-feed", kwargs={"makerspace_id": space_id})
    body = {"confirm_bearer_risk": True}
    real = checkin_client(outsider).post(url(home.pk), body, format="json")
    missing = checkin_client(outsider).post(url(home.pk + 1000000), body, format="json")
    _same(real, missing, (403, "permission_denied"))
    assert not MemberCalendarFeed.objects.exists()
    mine = checkin_client(owner).post(url(home.pk), body, format="json")
    assert mine.status_code == 200, mine.data
    assert MemberCalendarFeed.objects.get().membership.makerspace_id == home.pk


@pytest.mark.parametrize("kind,feature", [("shifts", "events.shifts_feed"), ("combined", "calendar.combined_feed")])
def test_personal_calendar_link_answers_a_person_with_no_standing_exactly_like_a_missing_space(kind, feature):
    from apps.events.models import PersonalCalendarFeed
    from tests.l18_local.helpers import switch
    home, other = make_space("ef2-pf-home-" + kind), make_space("ef2-pf-other-" + kind)
    switch(home, feature)
    owner, outsider = make_member(home, "owner"), make_member(other, "outsider")

    def url(space_id):
        return reverse("member-personal-calendar-feed", kwargs={"makerspace_id": space_id, "kind": kind})
    real = client_for(outsider).post(url(home.pk), {}, format="json")
    missing = client_for(outsider).post(url(home.pk + 1000000), {}, format="json")
    _same(real, missing, (404, "feature_disabled"))
    assert not PersonalCalendarFeed.objects.exists()
    mine = client_for(owner).post(url(home.pk), {}, format="json")
    assert mine.status_code == 200, mine.data
    assert PersonalCalendarFeed.objects.get(user=owner, kind=kind).revoked_at is None
    foreign_revoke = client_for(outsider).delete(url(home.pk))
    missing_revoke = client_for(outsider).delete(url(home.pk + 1000000))
    _same(foreign_revoke, missing_revoke, (404, "feature_disabled"))
    assert PersonalCalendarFeed.objects.get(user=owner, kind=kind).revoked_at is None
    revoked = client_for(owner).delete(url(home.pk))
    assert revoked.status_code == 204
    assert PersonalCalendarFeed.objects.get(user=owner, kind=kind).revoked_at is not None
