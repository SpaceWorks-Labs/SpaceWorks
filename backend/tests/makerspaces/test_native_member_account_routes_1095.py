"""Decision 1095: account-wide member routes work on native exactly as in the browser.

A member acting on their own organization membership, projects, achievements or timeline reaches the route
with `X-Makerspace-Id` (the selection still pins the grant). Ownership is the view's: a foreign or missing id
answers the identical 404 on both transports. Staff, organization-governance and superadmin routes stay refused.
"""
from datetime import date

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounts.services_device_tokens import issue_device_token_pair
from apps.makerspaces.account_profile import account_profile_for
from apps.makerspaces.models import AccountTimelineEntry, Makerspace
from apps.makerspaces.models_account_profile import AccountProject, ProfileAchievement
from apps.organizations.models import Organization, OrganizationMembership
from tests.accounts.account_factories import device_grant, make_membership

pytestmark = [pytest.mark.django_db, pytest.mark.area_mobile]
MISSING = 987654


def _person(space, username):
    user = User.objects.create_user(username=username, email=f"{username}@example.test", access_status="active")
    make_membership(user, space)
    return user


def _client(user, space, native):
    client = APIClient()
    if native:
        access, _refresh, _family = issue_device_token_pair(user, device_grant(user))
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}", HTTP_X_MAKERSPACE_ID=str(space.pk))
    else:
        client.force_authenticate(user)
    return client


@pytest.fixture
def world():
    space = Makerspace.objects.create(name="Native member space", slug="native-member-1095")
    owner, other = _person(space, "n1095-owner"), _person(space, "n1095-other")
    rows = {}
    for key, person in (("own", owner), ("foreign", other)):
        profile = account_profile_for(person)
        org = Organization.objects.create(name=f"Org {key}", slug=f"org-{key}-1095")
        OrganizationMembership.objects.create(organization=org, user=person)
        rows[key] = {
            "org": org.pk,
            "project": AccountProject.objects.create(profile=profile, title=f"Project {key}").pk,
            "achievement": ProfileAchievement.objects.create(profile=profile, title=f"Win {key}").pk,
            "timeline": AccountTimelineEntry.objects.create(
                profile=profile, kind="experience", title=f"Job {key}", start=date(2026, 1, 1)).pk,
        }
    return space, owner, rows


# (method, path template, body, key of the row id)
ROUTES = (
    ("get", "/api/v1/member/organizations/{id}/leave/", None, "org"),
    ("get", "/api/v1/member/projects/{id}", None, "project"),
    ("patch", "/api/v1/member/projects/{id}", {"title": "Renamed"}, "project"),
    ("patch", "/api/v1/member/profile/achievements/{id}", {"title": "Renamed"}, "achievement"),
    ("patch", "/api/v1/member/profile/timeline/{id}", {"title": "Renamed"}, "timeline"),
)


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("method,template,body,key", ROUTES)
def test_owner_succeeds_and_foreign_or_missing_id_is_the_identical_404(world, native, method, template, body, key):
    space, owner, rows = world
    client = _client(owner, space, native)
    call = lambda pk: getattr(client, method)(template.format(id=pk), body, format="json")
    assert call(rows["own"][key]).status_code == 200
    foreign, missing = call(rows["foreign"][key]), call(MISSING)
    assert foreign.status_code == missing.status_code == 404
    assert foreign.content == missing.content


@pytest.mark.parametrize("path", [
    "/api/v1/member/organizations/", "/api/v1/member/projects", "/api/v1/member/profile/achievements",
    "/api/v1/member/profile/timeline",
])
def test_lists_answer_the_same_on_both_transports(world, path):
    space, owner, _rows = world
    native, browser = _client(owner, space, True).get(path), _client(owner, space, False).get(path)
    assert native.status_code == browser.status_code == 200
    assert native.json() == browser.json()


@pytest.mark.parametrize("path", [
    "/api/v1/admin/organizations/", "/api/v1/admin/organizations/{org}/",
    "/api/v1/admin/organizations/{org}/invitations/",
    "/api/v1/admin/makerspace/{space}/inventory",
])
def test_governance_and_staff_routes_stay_refused_on_native(world, path):
    space, owner, rows = world
    response = _client(owner, space, True).get(path.format(org=rows["own"]["org"], space=space.pk))
    assert response.status_code == 403


def test_leave_post_conceals_a_foreign_organization_exactly_like_a_missing_one(world):
    import uuid

    from tests.stage4.helpers import bearer_client
    space, owner, rows = world
    client = bearer_client(owner, recent=True)
    body = {"operation_id": str(uuid.uuid4()), "expected_version": 1}
    # `foreign` is another person's organization: the owner holds no membership in it.
    other_org = Organization.objects.create(name="Not mine", slug="not-mine-1095")
    foreign = client.post(f"/api/v1/member/organizations/{other_org.pk}/leave/", body, format="json")
    missing = client.post(f"/api/v1/member/organizations/{MISSING}/leave/", body, format="json")
    assert foreign.status_code == missing.status_code == 404
    assert foreign.content == missing.content


def test_programme_list_conceals_unknown_and_hidden_organizations_but_lists_a_public_empty_one():
    anon = APIClient()
    url = "/api/v1/public/organizations/{}/id-programmes"
    Organization.objects.create(name="Hidden", slug="hidden-prog-1101", public_profile_enabled=False)
    Organization.objects.create(name="Public", slug="public-prog-1101", public_profile_enabled=True)
    unknown = anon.get(url.format("no-such-org-1101"))
    hidden = anon.get(url.format("hidden-prog-1101"))
    assert unknown.status_code == hidden.status_code == 404
    assert unknown.content == hidden.content
    empty = anon.get(url.format("public-prog-1101"))
    assert (empty.status_code, empty.json()) == (200, [])


def test_native_member_cannot_reach_admin_adapter_watch_routes(world):
    import uuid
    space, owner, _rows = world
    client = _client(owner, space, True)
    for path in (f"/api/v1/admin/adapter-watches/{uuid.uuid4()}", f"/api/v1/admin/adapter-bindings/{uuid.uuid4()}/watch"):
        response = client.get(path)
        assert response.status_code in (403, 404, 405), (path, response.status_code)
        assert response.status_code != 200
