"""FIX-EVENTS-3: personal feed membership, certificate owner concealment, owner certificate download admission."""
from unittest.mock import Mock

import pytest
from django.utils import timezone
from django.urls import reverse

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.events.models import EventAttendanceCertificate, PersonalCalendarFeed
from apps.events.services_certificates import create_pending
from apps.makerspaces.models import Makerspace, MakerspaceMembership, MakerspaceRole
from tests.events.checkin_helpers import make_member
from tests.events.test_lane_e_designs import design, response_for  # noqa: F401  (fixture)
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db


def _outsider(label):
    return User.objects.create_user(username=f"outsider-{label}", email=f"outsider-{label}@example.test",
                                    display_name="Outsider", phone="1234567890",
                                    access_status=User.AccessStatus.ACTIVE)


@pytest.mark.parametrize("kind", ["shifts", "combined"])
def test_a_non_member_cannot_create_a_personal_calendar_feed_in_a_space(kind):
    space = live_space("fev3-feed", MODULE_KEYS)
    stranger = _outsider("feed")
    url = reverse("member-personal-calendar-feed", args=[space.pk, kind])
    before = AuditLog.objects.count()
    response = authenticated_client(stranger).post(url, {}, format="json")
    assert (response.status_code, response.data["code"]) == (404, "feature_disabled")
    assert not PersonalCalendarFeed.objects.filter(makerspace=space).exists()
    assert AuditLog.objects.count() == before
    read = authenticated_client(stranger).get(url)
    assert (read.status_code, read.data["code"]) == (404, "feature_disabled")
    member = make_member(space, "fev3-member")
    assert authenticated_client(member).post(url, {}, format="json").status_code == 200
    assert PersonalCalendarFeed.objects.filter(makerspace=space, user=member, kind=kind).count() == 1


def test_certificate_owner_routes_answer_an_archived_space_like_a_missing_one():
    space = live_space("fev3-archived", MODULE_KEYS)
    member = make_member(space, "fev3-owner")
    client = authenticated_client(member)
    routes = {
        "events-programme-member-certificates": ([], "get"),
        "events-programme-member-certificate-holder-name": ([1], "post"),
        "events-programme-member-certificate-share-image": ([1], "get"),
    }
    missing = space.pk + 100000
    Makerspace.objects.filter(pk=space.pk).update(archived_at=timezone.now())

    def ask(name, space_id, extra, verb):
        return getattr(client, verb)(reverse(name, args=[space_id, *extra]))

    for name, (extra, verb) in routes.items():
        gone, archived = ask(name, missing, extra, verb), ask(name, space.pk, extra, verb)
        assert gone.status_code == 404, name
        assert (archived.status_code, archived.content) == (gone.status_code, gone.content), name


def test_a_member_downloads_their_own_certificate_without_a_500(design, monkeypatch):  # noqa: F811
    space, manager, editor, event, grant = design
    response = response_for(event)
    monkeypatch.setattr("apps.events.services_certificates.store_immutable_pdf", Mock(return_value=(123, "a" * 64)))
    monkeypatch.setattr("apps.events.certificates.lifecycle.presigned_download", lambda key: "https://files.example/c.pdf")
    certificate = create_pending(response)
    owner = response.registration.member
    MakerspaceMembership.objects.get_or_create(
        user=owner, makerspace=space, defaults={"role": MakerspaceMembership.Role.CUSTOM, "status": "active",
        "assigned_role": MakerspaceRole.objects.get(makerspace=space, slug="member")})
    result = authenticated_client(owner).get(
        reverse("member-event-certificate-download", args=[space.pk, certificate.pk]))
    assert result.status_code == 200, getattr(result, "data", result.content)
    assert result.data["url"] == "https://files.example/c.pdf"
    assert EventAttendanceCertificate.objects.get(pk=certificate.pk).status == "active"
    assert AuditLog.objects.filter(action="event.certificate_downloaded").exists()

