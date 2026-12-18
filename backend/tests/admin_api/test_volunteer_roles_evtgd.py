"""EVT-GAP-D (decisions 1150/1169): the four staff volunteer routes x every catalogue role, exact refusals.

Authority is `manage_members` (views_community_volunteer `staff_space`). A refused role posts a VALID body, so a refusal
is the authority check and not validation. A refusal writes no row and no audit. The states and foreign-id proofs live in
`tests/makerspaces/test_flow_member_volunteer_gmem3.py`.
"""
import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.makerspaces.models import VolunteerCredit, VolunteerHourEntry
from apps.makerspaces.role_catalog import ROLE_BY_SLUG, ROLE_CATALOG
from tests.fixed_roles.helpers import staff_account
from tests.hardware_requests.test_cross_audit_roles_cx9_wp1 import role_client
from tests.money_modes.test_volunteer_credit import _today, _world

pytestmark = pytest.mark.django_db(transaction=True)
ROLES = [pytest.param(role, id=role.slug) for role in ROLE_CATALOG]
ROUTES = ["admin-volunteer-hours", "admin-volunteer-hours-decide", "admin-volunteer-credit-void",
          "admin-volunteer-hours-import"]
SUCCESS = {"admin-volunteer-hours": 201, "admin-volunteer-hours-decide": 200, "admin-volunteer-credit-void": 200,
           "admin-volunteer-hours-import": 200}


def _request(route, space, member):
    entry = VolunteerHourEntry.objects.create(makerspace=space, member=member, minutes=30, worked_on=_today())
    credit = VolunteerCredit.objects.create(makerspace=space, member=member, kind="discount", amount=5, currency="USD")
    if route == "admin-volunteer-hours":
        return reverse(route, args=[space.pk]), {"member_id": member.pk, "minutes": 30, "worked_on": _today().isoformat()}
    if route == "admin-volunteer-hours-decide":
        return reverse(route, args=[space.pk, entry.pk]), {"approve": False, "note": "role matrix"}
    if route == "admin-volunteer-credit-void":
        return reverse(route, args=[space.pk, credit.pk]), {"reason": "role matrix"}
    return reverse(route, args=[space.pk]), {}


@pytest.mark.parametrize("route", ROUTES)
@pytest.mark.parametrize("role", ROLES)
def test_every_catalogue_role_gets_exactly_its_authority_on_the_volunteer_routes(role, route):
    space, _boss, member, _plan, _m = _world(per=60)
    actor = staff_account(space, f"evtgd-vol-{role.slug}"[:40], role.slug)
    client = role_client(actor, space, False, role.slug == "member")
    url, body = _request(route, space, member)
    entries, credits, audits = (VolunteerHourEntry.objects.count(), VolunteerCredit.objects.count(), AuditLog.objects.count())
    response = client.post(url, body, format="json")
    if "manage_members" in ROLE_BY_SLUG[role.slug].granted_actions:
        assert response.status_code == SUCCESS[route], (role.slug, route, response.data)
        return
    assert (response.status_code, response.data["code"]) == (403, "permission_denied"), (role.slug, route, response.data)
    assert (VolunteerHourEntry.objects.count(), VolunteerCredit.objects.count(), AuditLog.objects.count()) == (
        entries, credits, audits)


@pytest.mark.parametrize("route", ROUTES)
def test_anonymous_is_refused_on_every_volunteer_route(route):
    space, _boss, member, _plan, _m = _world(per=60)
    url, body = _request(route, space, member)
    response = APIClient().post(url, body, format="json")
    assert (response.status_code, response.data["code"]) == (401, "not_authenticated")


def test_a_foreign_credit_and_a_missing_credit_get_the_same_404_on_void():
    from tests.makerspaces.test_membership_j1 import space as make_space, user

    space, staff, _member, _plan, _m = _world(per=60)
    other, other_member = make_space("evtgd-vol-other"), user("evtgd-vol-other-member")
    credit = VolunteerCredit.objects.create(makerspace=other, member=other_member, kind="discount", amount=5, currency="USD")
    client = APIClient()
    client.force_authenticate(staff)
    foreign = client.post(reverse("admin-volunteer-credit-void", args=[space.pk, credit.pk]), {"reason": "x"}, format="json")
    missing = client.post(reverse("admin-volunteer-credit-void", args=[space.pk, credit.pk + 100000]), {"reason": "x"}, format="json")
    assert foreign.status_code == missing.status_code == 404 and foreign.data == missing.data
    credit.refresh_from_db()
    assert credit.status == "available"
