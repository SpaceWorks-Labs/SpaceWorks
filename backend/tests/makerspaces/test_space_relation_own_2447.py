"""The other side of decision 2447: concealment from strangers takes nothing from the space's own people."""
import re

import pytest
from django.utils import timezone

from apps.accounts import rbac
from apps.hardware_requests.models import HardwareRequest
from apps.makerspaces.models import Makerspace, MakerspaceMembership, MakerspaceRole
from apps.organizations.models import Organization, OrganizationMakerspace, OrganizationMembership
from apps.tenant_migration.http_tenant_protocols import PAUSED_MEMBER_READS, PAUSED_MEMBER_WRITES, STAFF_OBJECT_ROUTES
from tests.api_r2.test_person_credentials import _manager
from tests.events.checkin_helpers import make_event
from tests.makerspaces.test_membership_j1 import user
from tests.makerspaces.test_space_relation_routes_r2 import _space
from tests.makerspaces.test_stranger_walk_2447 import _routes
from tests.return_helpers import authenticated_client, make_product, make_user
from tests.stage4.helpers import bearer_client

pytestmark = pytest.mark.django_db
#: Refusals a member must never read for a space the operator paused: they would ask them to join or renew.
NEVER = {"membership_required", "permission_denied"}


def _member(space, name):
    person = user(name)
    MakerspaceMembership.objects.create(makerspace=space, user=person, status="active")
    return person


def _paused(space):
    Makerspace.objects.filter(pk=space.pk).update(lifecycle_state="suspended")


def _reads(space):
    for route, entry in _routes():
        if route.startswith("api/v1") and entry.name in PAUSED_MEMBER_READS | PAUSED_MEMBER_WRITES and "<int:makerspace_id>" in route:
            path = route.replace("<int:makerspace_id>", str(space.pk))
            for method in (m for m in ("get", "post", "delete") if hasattr(entry.callback.cls, m)):
                if method == "get" or not hasattr(entry.callback.cls, "get"):
                    yield entry.name, method, "/" + re.sub(r"<[^>]+>", "1", path)


def test_a_member_of_a_paused_space_is_told_it_is_paused_and_a_stranger_is_not():
    space = _space("own-paused")
    member = authenticated_client(_member(space, "own-paused-member"))
    stranger = authenticated_client(user("own-paused-stranger"))
    _paused(space)
    walked = set()
    wrong = []
    for name, method, url in _reads(space):
        answer = getattr(member, method)(url)
        if (answer.status_code, answer.json()["code"]) != (423, "space_suspended"):
            wrong.append((name, method, answer.status_code, answer.json()["code"]))
        assert getattr(stranger, method)(url).status_code != 423, name
        walked.add(name)
    assert not wrong, wrong
    assert walked == (PAUSED_MEMBER_READS - STAFF_OBJECT_ROUTES) | PAUSED_MEMBER_WRITES, walked


def test_the_platform_operator_is_not_refused_in_a_paused_space():
    space = _space("own-operator")
    operator = bearer_client(make_user("own-operator-admin", role="superadmin"))
    _paused(space)
    for name, method, url in _reads(space):
        answer = getattr(operator, method)(url)
        assert answer.status_code != 423 and answer.json().get("code") != "space_suspended", (name, answer.content)


@pytest.mark.parametrize("state", [{"lifecycle_state": "suspended"}, {"archived_at": timezone.now()}],
                         ids=["suspended", "archived"])
def test_a_member_keeps_their_own_money(state):
    space = _space("own-money")
    member = authenticated_client(_member(space, "own-money-member"))
    Makerspace.objects.filter(pk=space.pk).update(**state)
    answer = member.get(f"/api/v1/member/makerspaces/{space.pk}/payments")
    assert answer.status_code == 200, answer.content


def test_a_member_of_an_archived_space_keeps_their_prizes_and_volunteer_lists():
    space = _space("own-archived")
    event = make_event(space)
    member = authenticated_client(_member(space, "own-archived-member"))
    Makerspace.objects.filter(pk=space.pk).update(archived_at=timezone.now())
    base = f"/api/v1/member/makerspaces/{space.pk}/"
    for url in (base + "prizes/", base + f"events/{event.pk}/role-postings/",
                base + f"events/{event.pk}/role-applications/"):
        answer = member.get(url)
        assert answer.status_code == 200, (url, answer.content)
        assert answer.json()["count"] == 0


def test_a_paused_object_looks_missing_to_a_stranger_and_paused_to_the_spaces_own_staff():
    space = _space("own-object")
    staff = _manager(space)
    loan = HardwareRequest.objects.create(makerspace=space, requester=staff, requester_username=staff.username,
                                          status="issued")
    product = make_product(space)
    stranger, own = authenticated_client(user("own-object-stranger")), authenticated_client(staff)
    member = _member(space, "own-object-member")
    elsewhere = _manager(_space("own-object-elsewhere"))
    outsiders = [stranger, authenticated_client(member), authenticated_client(elsewhere)]
    _paused(space)
    for url, pk in (("/api/v1/admin/requests/{}/timeline", loan.pk),
                    ("/api/v1/admin/inventory/{}/chain-of-custody", product.pk)):
        for other in outsiders:  # nobody without the right learns that the number is real
            missing, real = other.get(url.format(2147483647)), other.get(url.format(pk))
            assert (real.status_code, real.content) == (missing.status_code, missing.content), url
        answer = own.get(url.format(pk))
        assert (answer.status_code, answer.json()["code"]) == (423, "space_suspended"), (url, answer.content)


def test_staff_through_the_owning_organization_are_told_it_is_paused_while_it_holds_the_space():
    space = _space("own-org")
    organization = Organization.objects.create(name="Own org", slug="own-org-holder")
    OrganizationMakerspace.objects.create(organization=organization, makerspace=space, relationship="owner")
    owner = user("own-org-owner")
    OrganizationMembership.objects.create(organization=organization, user=owner,
                                          granted_actions=[rbac.Action.VIEW_AUDIT])
    product = make_product(space)
    url = "/api/v1/admin/inventory/{}/chain-of-custody"
    client = authenticated_client(owner)
    _paused(space)
    answer = client.get(url.format(product.pk))
    assert (answer.status_code, answer.json()["code"]) == (423, "space_suspended"), answer.content
    OrganizationMakerspace.objects.filter(organization=organization, makerspace=space).delete()
    missing, real = client.get(url.format(2147483647)), client.get(url.format(product.pk))
    assert (real.status_code, real.content) == (missing.status_code, missing.content)
    assert real.status_code != 423


def _own_staff_holding(space, right):
    if right == rbac.Action.MANAGE_MAKERSPACE:
        return _manager(space)
    person = make_user("own-right-staff", access_status="active", account_kind="staff", staff_makerspace=space)
    role = MakerspaceRole.objects.create(makerspace=space, name="Only", slug="only", granted_actions=[right])
    MakerspaceMembership.track_manager("staff").create(makerspace=space, user=person, track="staff", role="custom",
                                                       status="active", assigned_role=role)
    return person


@pytest.mark.parametrize("right", [rbac.Action.MANAGE_MAKERSPACE, rbac.Action.ACCEPT_REQUEST])
def test_a_right_through_the_organization_counts_in_a_paused_space_as_the_spaces_own_does(right):
    space = _space("org-right")
    organization = Organization.objects.create(name="Right org", slug="right-org")
    OrganizationMakerspace.objects.create(organization=organization, makerspace=space, relationship="owner")
    through_org = user("org-right-staff")
    OrganizationMembership.objects.create(organization=organization, user=through_org, granted_actions=[right])
    loan = HardwareRequest.objects.create(makerspace=space, requester=user("org-right-borrower"),
                                          requester_username="b", status="pending_approval")
    clients = [bearer_client(person) for person in (through_org, _own_staff_holding(space, right))]
    _paused(space)
    base = "/api/v1/admin/requests/{}/{}"
    for method, tail in (("get", "timeline"), ("post", "accept")):
        org, own = (getattr(client, method)(base.format(loan.pk, tail)) for client in clients)
        assert (org.status_code, org.content) == (own.status_code, own.content), (right, tail)
    if right == rbac.Action.MANAGE_MAKERSPACE:  # a manager is told; the other right reads as its own staff does
        answer = clients[0].get(base.format(loan.pk, "timeline"))
        assert (answer.status_code, answer.json()["code"]) == (423, "space_suspended"), answer.content
