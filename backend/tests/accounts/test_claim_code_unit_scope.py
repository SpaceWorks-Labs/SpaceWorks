"""aud-security-3 LSA-F1, LSA-F2: a unit-limited desk hands codes to, and witnesses waivers for, its own unit only."""
from types import SimpleNamespace

import pytest
from django.urls import reverse

from apps.accounts.models import MemberClaimCode
from apps.makerspaces.models import (
    Makerspace, MakerspaceMembership, MakerspaceWaiver, MembershipUnit, MemberUnit, StaffUnitScope,
)
from apps.makerspaces.walk_in_services import create_walk_in_member
from tests.handout_roles import make_handout_member
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db


@pytest.fixture
def desk():
    space = Makerspace.objects.create(name="Scoped desk", slug="scoped-desk")
    space.enabled_modules = sorted({*space.enabled_modules, "membership"})
    space.enabled_features = sorted({*space.enabled_features, "membership.units", "membership.unit_scoped_staff"})
    space.save(update_fields=["enabled_modules", "enabled_features"])
    wide, lead = make_handout_member("scoped-desk-wide", space), make_handout_member("scoped-desk-lead", space)
    near = create_walk_in_member(wide, space, display_name="Near")
    far = create_walk_in_member(wide, space, display_name="Far")
    units = {code: MemberUnit.objects.create(makerspace=space, code=code, name=code, slug=code.lower(), path=f"/{code}/")
             for code in ("IN", "OUT")}
    MembershipUnit.objects.create(makerspace=space, membership=near, unit=units["IN"])
    MembershipUnit.objects.create(makerspace=space, membership=far, unit=units["OUT"])
    StaffUnitScope.objects.create(makerspace=space, unit=units["IN"],
                                  membership=MakerspaceMembership.staff_tracks.get(makerspace=space, user=lead))
    url = f"/api/v1/admin/makerspaces/{space.pk}/member-claim-codes"
    return SimpleNamespace(space=space, near=near, far=far, url=url, wide=authenticated_client(wide),
                           lead=authenticated_client(lead))


def _issue(client, desk, membership_id):
    return client.post(desk.url, {"membership_id": membership_id}, format="json")


def test_a_unit_limited_desk_issues_codes_only_inside_its_unit(desk):
    refused, missing = _issue(desk.lead, desk, desk.far.pk), _issue(desk.lead, desk, 99999999)
    assert refused.status_code == missing.status_code == 404
    assert refused.content == missing.content
    assert not MemberClaimCode.objects.filter(membership=desk.far).exists()
    assert _issue(desk.lead, desk, desk.near.pk).status_code == 201
    assert _issue(desk.wide, desk, desk.far.pk).status_code == 201


def test_a_unit_limited_desk_lists_and_revokes_only_its_own_codes(desk):
    near = _issue(desk.wide, desk, desk.near.pk).data["id"]
    far = _issue(desk.wide, desk, desk.far.pk).data["id"]
    assert [row["id"] for row in desk.lead.get(desk.url).data] == [near]
    assert {row["id"] for row in desk.wide.get(desk.url).data} == {near, far}
    revoke = lambda pk: desk.lead.post(f"{desk.url}/{pk}/revoke")  # noqa: E731
    refused, missing = revoke(far), revoke(99999999)
    assert refused.status_code == missing.status_code == 404
    assert refused.content == missing.content
    assert MemberClaimCode.objects.get(pk=far).revoked_at is None
    assert revoke(near).status_code == 200


def test_a_unit_limited_desk_witnesses_waivers_only_inside_its_unit(desk):
    MakerspaceWaiver.objects.create(makerspace=desk.space, version="1", body="Be careful", is_active=True)

    def witness(client, pk):
        return client.post(reverse("admin-membership-waiver-witness", kwargs={"pk": pk}), {}, format="json")

    refused, missing = witness(desk.lead, desk.far.pk), witness(desk.lead, 99999999)
    assert refused.status_code == missing.status_code == 404
    assert refused.content == missing.content
    desk.far.refresh_from_db()
    assert desk.far.witnessed_at is None
    assert witness(desk.lead, desk.near.pk).status_code == 200
    assert witness(desk.wide, desk.far.pk).status_code == 200
