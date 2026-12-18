from datetime import timedelta
from uuid import uuid4

import pytest
from django.core.cache import cache
from django.utils import timezone
from rest_framework.renderers import JSONRenderer
from rest_framework.serializers import DateTimeField
from rest_framework.test import APIClient

from apps.events.models import EventCrewMember, EventParticipationSettings
from apps.makerspaces.account_profile import ensure_legacy_pointer
from apps.makerspaces.models import AccountProfile, MakerspaceMembership
from apps.makerspaces.public_profile_handles import claim_handle
from tests.events.checkin_helpers import make_event, make_member
from tests.makerspaces.test_public_stats_holder_names import current_loan  # noqa: F401
from tests.public_pages.conftest import page_owner  # noqa: F401

pytestmark = pytest.mark.django_db

HANDLE = "public.workshop"


@pytest.fixture(autouse=True)
def public_settings(settings):
    settings.API_CLIENT_AUTH_REQUIRED = False
    settings.INFRA_HOSTS = ["testserver", "localhost"]
    settings.PUBLIC_APP_BASE_URL = "http://testserver"
    cache.clear()


def _blank_login_name(user):
    user.display_name = user.first_name = user.last_name = ""
    user.set_password("contract-test-password")
    user.save(update_fields=["display_name", "first_name", "last_name", "password"])
    claim_handle(user, HANDLE)
    assert user.username != HANDLE


def _open_profile(user):
    _blank_login_name(user)
    AccountProfile.objects.update_or_create(user=user, defaults={
        "is_visible": True, "public_visible": True, "public_consented_at": timezone.now(),
    })


def _enable(space, *, modules=(), features=()):
    space.enabled_modules = sorted(set(space.enabled_modules) | set(modules))
    space.enabled_features = sorted(set(space.enabled_features) | set(features))
    space.save(update_fields=["enabled_modules", "enabled_features"])


def test_anonymous_event_crew_uses_the_public_handle(membership):
    from apps.makerspaces.public_page_crew import crew_section

    space, user = membership.makerspace, membership.user
    _enable(space, modules=["events"], features=["events.crew"])
    _open_profile(user)
    event = make_event(space)
    EventParticipationSettings.objects.create(event=event, makerspace=space, crew_public_section=True)
    EventCrewMember.objects.create(event=event, makerspace=space, member=user, crew_role="Host",
                                   state="approved", show_publicly=True)

    response = APIClient().get(f"/api/v1/public/event-programmes/{event.public_token}/crew/")

    expected = [{"handle": HANDLE, "display_name": HANDLE, "crew_role": "Host", "kind": None}]
    assert response.status_code == 200
    assert response.json() == expected
    assert user.username.encode() not in response.content
    section = crew_section("event", event, "Crew")
    assert section == {"title": "Crew", "results": expected}
    assert user.username.encode() not in JSONRenderer().render(section)


def test_event_member_card_uses_the_public_handle(monkeypatch):
    from apps.events.profile_photos import policy
    from apps.events.profile_photos.models import EventMemberCard
    from apps.events.profile_photos.projection import project_public
    from tests.events.programme.profile_photos.test_selection import choose, setup

    event, user, profile = setup()
    _open_profile(user)
    monkeypatch.setattr(policy, "_public_surfaces", {"team": lambda **kwargs: True})
    choose(event, user, profile, public_card_consent=True, public_card_scopes=["team"])

    value = project_public(event_id=event.pk, member_id=user.pk, scope="team")

    card = EventMemberCard.objects.get(presentation__member=user, presentation__event=event, scope="team")
    assert value == {"name": HANDLE, "skills": profile.skills[:20], "role": "team",
                     "profile_url": f"http://testserver/{HANDLE}",
                     "photo_url": f"/api/v1/public/event-programmes/{event.public_token}/member-cards/{card.public_id}/photo/"}
    assert user.username.encode() not in JSONRenderer().render(value)


def test_anonymous_event_gallery_uses_public_names_for_project_members():
    from apps.events.profile_photos.models import EventMemberCard, EventMemberPresentation
    from tests.events.route_helpers_cx11a_a2 import staff_world
    from tests.events.test_gallery_routes_cx11a_a2 import gallery

    _, _, _, rows = staff_world(False)
    _, entry, _, _ = gallery(rows)
    event, membership = rows["event"], rows["membership"]
    user = membership.user
    _open_profile(user)
    presentation = EventMemberPresentation.objects.create(event=event, member=user,
        selected_membership=membership, selected_profile=ensure_legacy_pointer(membership),
        public_card_consent=True, public_card_scopes=["team"])
    EventMemberCard.objects.create(presentation=presentation, scope="team")

    response = APIClient().get(f"/api/v1/public/event-programmes/{event.public_token}/gallery/{entry.public_id}/")

    assert response.status_code == 200
    assert response.json()["members"] == [{"display_name": HANDLE, "profile_url": f"/{HANDLE}"}]
    assert user.username.encode() not in response.content


@pytest.mark.django_db(transaction=True)
def test_anonymous_pages_team_keeps_the_public_handle_and_preview_keeps_its_name(page_owner):
    from apps.makerspaces import public_page_services as pages

    space, actor = page_owner
    _enable(space, modules=["membership", "member_accounts"])
    user = make_member(space, "private-page-team", display_name="")
    _open_profile(user)
    profile = ensure_legacy_pointer(MakerspaceMembership.objects.get(makerspace=space, user=user))
    state = pages.change_handle("makerspace", space.pk, actor=actor, version=0, handle="public.team.page")
    document = state["document"]
    section_id, slot_id = str(uuid4()), str(uuid4())
    document["sections"].append({"id": section_id, "type": "team", "enabled": True,
        "payload": {"title": "Team", "entries": [
            {"id": slot_id, "kind": "member", "profile_id": profile.pk, "role": "Host"},
        ]}})
    state = pages.save("makerspace", space.pk, actor=actor, version=state["version"], document=document)
    state = pages.publish("makerspace", space.pk, actor=actor, version=state["version"],
                          draft_revision_id=state["draft_revision_id"])

    response = APIClient().get(f"/api/v1/public/{space.slug}/page/")

    entry = {"id": slot_id, "kind": "member", "role": "Host", "display_name": HANDLE, "handle": HANDLE,
             "url": f"http://testserver/@{HANDLE}", "avatar_url": None}
    assert response.status_code == 200
    assert _team_entries(response.json(), section_id) == [entry]
    assert user.username.encode() not in response.content
    preview = pages.preview("makerspace", space.pk, actor=actor, version=state["version"], document=document)
    assert _team_entries(preview, section_id) == [{**entry, "display_name": user.username}]


def _team_entries(page, section_id):
    return next(row["payload"]["entries"] for row in page["sections"] if row["id"] == section_id)


@pytest.mark.parametrize("paired", [False, True], ids=["public-page", "paired-display"])
def test_anonymous_here_now_uses_public_name_and_member_view_keeps_its_name(membership, paired):
    from apps.presence.display_pairing import digest
    from apps.presence.models import PresenceSession
    from apps.presence.models_display import DisplayScreen

    space, user = membership.makerspace, membership.user
    _enable(space, modules=["presence"], features=["presence.public_display"])
    _open_profile(user)
    start = timezone.now()
    PresenceSession.objects.create(makerspace=space, membership=membership, account=user, member=user,
                                   started_at=start, expires_at=start + timedelta(hours=1))
    client = APIClient()
    path = f"/api/v1/public/makerspaces/{space.slug}/presence/here-now/"

    person = {"handle": HANDLE, "display_name": HANDLE, "avatar_url": None, "headline": "", "status": None,
              "skills": [], "presence_status": "visiting", "since": start.isoformat()}
    public = {"audience": "public", "people": [person], "others_count": 0, "total": 1}
    if paired:
        token = "a" * 43
        DisplayScreen.objects.create(makerspace=space, token_digest=digest(token), code_expires_at=start,
                                     claimed_at=start, panels=["here_now"])
        response = client.get("/api/v1/space-displays/state/", HTTP_AUTHORIZATION=f"Display {token}")
        assert response.status_code == 200
        assert response.json()["here_now"] == public
        assert user.username.encode() not in response.content
        return

    response = client.get(path)
    assert response.status_code == 200
    assert response.json() == public
    assert user.username.encode() not in response.content
    client.force_authenticate(user)
    response = client.get(path)
    assert response.status_code == 200
    assert response.json() == {"audience": "member", "others_count": 0, "total": 1,
                               "people": [{**person, "display_name": user.username}]}


@pytest.mark.parametrize("snapshot_has_login", [False, True], ids=["empty-name", "name-copied-from-login"])
def test_anonymous_loan_stats_never_use_login_names(current_loan, snapshot_has_login):
    from apps.hardware_requests.models import HardwareRequest

    space, path = current_loan
    loan = HardwareRequest.objects.get(makerspace=space)
    borrower = loan.requester
    _blank_login_name(borrower)
    loan.requester_name = borrower.username if snapshot_has_login else ""
    loan.save(update_fields=["requester_name"])
    space.public_stats_show_holder_names = True
    space.save(update_fields=["public_stats_show_holder_names"])

    response = APIClient().get(path)

    assert response.status_code == 200
    timestamp = DateTimeField()
    assert response.json()["current_loans"] == [{"item_name": "Thermal Camera", "holder_name": "Member",
        "due": timestamp.to_representation(loan.return_due_at), "since": timestamp.to_representation(loan.issued_at)}]
    assert borrower.username.encode() not in response.content


def test_anonymous_member_card_verification_never_uses_login_name():
    from apps.card_designs import tokens
    from apps.makerspaces import member_card_services
    from tests.l3_local.test_card_verify_and_jobs import _check, _space, manager, member

    space = _space("member-card-public-name")
    user, membership = member(space)
    _blank_login_name(user)
    card = member_card_services.issue_card(manager(space), membership)
    card.verify_show_name = True
    card.save(update_fields=["verify_show_name"])

    response = _check(tokens.live("member_card", card).token)

    assert response.status_code == 200
    body = response.json()
    assert (body["status"], body["valid"], body["holder"]) == ("valid", True, {"name": "Member", "photo_url": None})
    assert user.username.encode() not in response.content


@pytest.fixture
def public_certificate():
    from apps.events.certificates.models import EventCertificatePublicationPolicy
    from tests.events.checkin_helpers import register
    from tests.idcards_best.certs.helpers import ended_event, issue

    space, event = ended_event("certificate-public-name")
    EventCertificatePublicationPolicy.objects.create(event=event, enabled=True)
    user = make_member(space, "private-certificate", display_name="")
    _blank_login_name(user)
    registration = register(event, user, status="attended")
    registration.name = user.username
    registration.save(update_fields=["name"])
    row = issue(event, "registration", registration.pk)
    row.holder_name_public = True
    row.save(update_fields=["holder_name_public"])
    return user, row


@pytest.mark.django_db(transaction=True)
def test_anonymous_certificate_verification_replaces_a_captured_login(public_certificate):
    from tests.idcards_best.certs.test_c7_c10_outputs import public_get

    user, row = public_certificate
    response = public_get(f"/api/v1/public/event-certificates/{row.serial}/verify/")

    assert response.status_code == 200
    assert (response.json()["status"], response.json()["recipient_name"]) == ("valid", "Member")
    assert user.username.encode() not in response.content
    assert row.recipient_name == user.username


@pytest.mark.django_db(transaction=True)
def test_anonymous_certificate_share_image_draws_the_public_name(public_certificate, monkeypatch):
    from apps.events.certificates import text_rendering
    from tests.idcards_best.certs.test_c7_c10_outputs import public_get

    user, row = public_certificate
    texts = []
    monkeypatch.setattr(text_rendering, "draw_text", lambda canvas, text, *args, **kwargs: texts.append(text))
    response = public_get(f"/api/v1/public/event-certificates/{row.serial}/share.png")

    assert (response.status_code, response["Content-Type"]) == (200, "image/png")
    assert texts[2] == "Member"
    assert user.username not in "\n".join(texts)


def test_anonymous_donation_page_replaces_a_captured_supporter_login(django_capture_on_commit_callbacks):
    from apps.payments.models import DonationCampaign
    from tests.l18_local.helpers import charge_for, gift, page_url, settle_offline, setup

    space, manager, donor = setup("donation-public-name")
    _blank_login_name(donor)
    campaign = DonationCampaign.objects.create(makerspace=space, name="Laser", slug="laser", currency="inr")
    donation, _ = gift(space, donor, amount="100", campaign=campaign.pk, recognize_publicly=True)
    assert donation.donor_name == donor.username
    with django_capture_on_commit_callbacks(execute=True):
        settle_offline(manager, charge_for(donation))

    response = APIClient().get(page_url(space))

    assert response.status_code == 200
    card = response.json()["campaigns"][0]
    assert (card["supporter_count"], card["supporters"]) == (1, ["Member"])
    assert donor.username.encode() not in response.content
