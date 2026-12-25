"""persona-fx-membership F11/F14: accept names the version read; an open applicant may read the text."""
import pytest
from rest_framework.test import APIClient

from apps.makerspaces.models import MakerspaceMembership, MakerspaceRole, MakerspaceWaiver, MembershipRequest
from tests.return_helpers import make_space, make_user

pytestmark = pytest.mark.django_db


def _space():
    space = make_space("waiver-version")
    space.enabled_modules = sorted(set(space.enabled_modules) | {"membership", "member_accounts"})
    space.save()
    MakerspaceWaiver.objects.create(makerspace=space, body="Text two", version="2", is_active=True)
    return space


def _client(name):
    user = make_user(name, access_status="active")
    client = APIClient()
    client.force_authenticate(user)
    return user, client


def test_accepting_an_old_version_is_refused_with_409():
    space = _space()
    user, client = _client("waiver-member")
    role = MakerspaceRole.objects.get(makerspace=space, slug="member")
    membership = MakerspaceMembership.objects.create(makerspace=space, user=user, assigned_role=role, role="custom")
    url = f"/api/v1/member/makerspaces/{space.pk}/waiver"
    response = client.post(f"{url}/accept", {"version": "1"}, format="json")
    assert response.status_code == 409 and response.data["code"] == "waiver_changed"
    membership.refresh_from_db()
    assert membership.waiver_version_accepted != "2"
    assert client.post(f"{url}/accept", {"version": "2"}, format="json").status_code == 200
    assert client.get(url).data["accepted_at"]


def test_only_an_open_applicant_reads_the_waiver_before_joining():
    space = _space()
    user, client = _client("waiver-applicant")
    url = f"/api/v1/member/makerspaces/{space.pk}/waiver"
    assert client.get(url).status_code == 404
    MembershipRequest.objects.create(makerspace=space, user=user, state="requested", kind="request")
    assert client.get(url).data["body"] == "Text two"
    assert client.post(f"{url}/accept", {"version": "2"}, format="json").status_code == 404
