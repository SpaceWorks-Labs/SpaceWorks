"""FLOW-STAFF 1.0.0 (decisions 1122/1123, round 3): front-desk people creation and claim codes."""

import pytest
from django.urls import reverse

from apps.makerspaces.models import MakerspaceMembership
from tests.accounts.account_factories import make_staff
from tests.admin_api.route_helpers_cx11a_a1 import model, role, setup
from tests.modules.switch_matrix_object_helpers import client_for

pytestmark = pytest.mark.django_db
PASSWORD = "Flow staff desk 19!"


def _staff_clients(space, *slugs):
    return [client_for(make_staff(space, username=f"fsd-{slug}", password=PASSWORD, role_slug=slug,
                                  access_status="active"), space, False) for slug in slugs]


def _walk_in(membership):
    user = membership.user
    user.is_walk_in = True
    user.set_unusable_password()
    user.email_verified_at = None
    user.save(update_fields=["is_walk_in", "password", "email_verified_at"])


def test_membership_create_by_membership_state_role_families_and_tenancy():
    space, actor, client, foreign, (live, _other) = setup(False)
    url = reverse("admin-membership-list-create", kwargs={"makerspace_id": space.pk})
    body = {"username": "fsd-created", "role_id": role(space).pk}
    created = client.post(url, body, format="json")
    assert created.status_code == 201, created.data  # a new person
    row = MakerspaceMembership.objects.get(pk=created.data["id"])
    for state in ("active", "revoked"):  # decision 2255: the same username never touches the earlier person
        MakerspaceMembership.objects.filter(pk=row.pk).update(status=state)
        again = client.post(url, {**body, "username": row.user.username}, format="json")
        assert again.status_code == 201, again.data
        assert again.data["user"]["id"] != row.user_id
        assert MakerspaceMembership.objects.get(pk=row.pk).status == state
    staff_role = {"username": "fsd-staffish", "role_id": role(space, "inventory_manager").pk}
    assert client.post(url, staff_role, format="json").status_code == 400  # staff roles never come through here
    for api in _staff_clients(space, "machine_manager", "handover", "inventory_manager"):
        assert api.post(url, {**body, "username": "fsd-nope"}, format="json").status_code == 403
    assert foreign.post(url, {**body, "username": "fsd-nope"}, format="json").status_code == 404
    assert not model("User", "accounts").objects.filter(username__regex=r"^fsd[-_](nope|staffish)").exists()


def test_walk_in_create_role_families_and_tenancy():
    space, actor, client, foreign, _members = setup(False)
    model("GuestPassPolicy").objects.create(makerspace=space, walk_in_registration_creates="membership")
    url = reverse("admin-walk-in-member-create", kwargs={"makerspace_id": space.pk})
    for api in _staff_clients(space, "machine_manager", "event_manager"):
        assert api.post(url, {"display_name": "Nope"}, format="json").status_code == 403
    assert foreign.post(url, {"display_name": "Nope"}, format="json").status_code == 404
    assert client.post(url, {"display_name": "Counter person"}, format="json").status_code == 201
    handover = _staff_clients(space, "handover")[0]  # the front-desk role may name the stranger too
    assert handover.post(url, {"display_name": "Counter person two"}, format="json").status_code == 201


def test_claim_code_routes_by_code_state_role_families_and_tenancy():
    space, actor, client, foreign, (walk_in, regular) = setup(False)
    _walk_in(walk_in)
    issue = reverse("admin-member-claim-code-list-create", kwargs={"makerspace_id": space.pk})
    first = client.post(issue, {"membership_id": walk_in.pk}, format="json")
    assert first.status_code == 201, first.data  # eligible walk-in: issued
    assert client.post(issue, {"membership_id": regular.pk}, format="json").status_code == 409  # has credentials
    second = client.post(issue, {"membership_id": walk_in.pk}, format="json")
    assert second.status_code == 201  # re-issue retires the earlier code
    revoke = lambda row_id: reverse("admin-member-claim-code-revoke",  # noqa: E731
                                    kwargs={"makerspace_id": space.pk, "claim_id": row_id})
    old = model("MemberClaimCode", "accounts").objects.get(pk=first.data["id"])
    assert old.revoked_at is not None  # the earlier code is already revoked
    assert client.post(revoke(old.pk), format="json").status_code == 200  # revoked: idempotent
    assert client.post(revoke(second.data["id"]), format="json").status_code == 200  # active: allowed
    assert client.post(revoke(2147483647), format="json").status_code == 404  # unknown id
    for api in _staff_clients(space, "machine_manager", "event_manager"):
        assert api.post(issue, {"membership_id": walk_in.pk}, format="json").status_code == 403
        assert api.post(revoke(second.data["id"]), format="json").status_code == 403
    assert foreign.post(issue, {"membership_id": walk_in.pk}, format="json").status_code == 404
    assert foreign.post(revoke(second.data["id"]), format="json").status_code == 404
