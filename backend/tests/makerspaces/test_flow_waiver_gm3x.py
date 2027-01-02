"""GAP-MEMBER3B (1150, 1169): the waiver publish route and the witnessed-acceptance route, exact statuses.

PUT ``admin-makerspace-waiver`` publishes (supersedes) or clears the one active waiver; POST
``admin-membership-waiver-witness`` stamps a member's acceptance of the CURRENT version, once per call, with the staff
actor recorded. Both routes refuse anyone without standing before reading the body.
"""
import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.makerspaces.models import MakerspaceMembership, MakerspaceWaiver
from tests.fixed_roles.helpers import staff_account
from tests.makerspaces.test_membership_plans import member
from tests.return_helpers import authenticated_client, make_space

pytestmark = pytest.mark.django_db


def _put(client, space, body):
    return client.put(reverse("admin-makerspace-waiver", args=[space.pk]), body, format="json")


def _witness(client, pk, body=None):
    return client.post(reverse("admin-membership-waiver-witness", args=[pk]), body or {}, format="json")


def test_publishing_supersedes_the_active_version_refuses_a_repeated_version_and_clearing_is_idempotent():
    space = make_space("gm3x-waiver-life")
    client = authenticated_client(staff_account(space, "gm3x-waiver-life-sm", "space_manager"))
    first = _put(client, space, {"version": "v1", "body": "Sign here."})
    assert first.status_code == 200 and first.data == {"has_waiver": True, "version": "v1"}
    second = _put(client, space, {"version": "v2", "body": "New text."})
    assert second.status_code == 200 and second.data["version"] == "v2"
    assert list(MakerspaceWaiver.objects.filter(makerspace=space, is_active=True).values_list("version", flat=True)) == ["v2"]
    repeated = _put(client, space, {"version": "v2", "body": "Again."})
    assert repeated.status_code == 400 and "version" in repeated.data
    assert MakerspaceWaiver.objects.filter(makerspace=space).count() == 2
    cleared = _put(client, space, {"clear": True})
    assert cleared.status_code == 200 and cleared.data == {"has_waiver": False}
    assert not MakerspaceWaiver.objects.filter(makerspace=space, is_active=True).exists()
    again = _put(client, space, {"clear": True})
    assert again.status_code == 200 and again.data == {"has_waiver": False}
    assert AuditLog.objects.filter(action="makerspace.waiver_deactivated", makerspace=space).count() == 1
    assert AuditLog.objects.filter(action="makerspace.waiver_published", makerspace=space).count() == 2


def test_a_publish_without_body_or_version_is_400_and_changes_nothing():
    space = make_space("gm3x-waiver-bad")
    client = authenticated_client(staff_account(space, "gm3x-waiver-bad-sm", "space_manager"))
    assert _put(client, space, {"version": "v1"}).status_code == 400
    assert _put(client, space, {"body": "Text only."}).status_code == 400
    assert _put(client, space, {"version": "v1", "body": "   "}).status_code == 400
    assert not MakerspaceWaiver.objects.filter(makerspace=space).exists()


def test_witnessing_stamps_the_current_version_and_the_actor_each_time_and_needs_an_active_waiver():
    space = make_space("gm3x-waiver-wit")
    manager = staff_account(space, "gm3x-waiver-wit-sm", "space_manager")
    holder = member("gm3x-waiver-wit", space)
    client = authenticated_client(manager)
    none = _witness(client, holder.pk)
    assert none.status_code == 400 and "no active waiver" in str(none.data)
    _put(client, space, {"version": "v1", "body": "One."})
    ok = _witness(client, holder.pk)
    assert ok.status_code == 200, ok.content
    assert ok.data["membership_id"] == holder.pk and ok.data["waiver_version"] == "v1"
    holder.refresh_from_db()
    assert (holder.witnessed_waiver_version, holder.witnessed_by_id) == ("v1", manager.pk)
    _put(client, space, {"version": "v2", "body": "Two."})
    again = _witness(client, holder.pk)
    assert again.status_code == 200 and again.data["waiver_version"] == "v2"
    holder.refresh_from_db()
    assert holder.witnessed_waiver_version == "v2"
    assert AuditLog.objects.filter(action="membership.waiver_witnessed", makerspace=space).count() == 2


def test_a_revoked_membership_cannot_be_witnessed_and_stays_unstamped():
    space = make_space("gm3x-waiver-rev")
    manager = staff_account(space, "gm3x-waiver-rev-sm", "space_manager")
    holder = member("gm3x-waiver-rev", space)
    client = authenticated_client(manager)
    _put(client, space, {"version": "v1", "body": "One."})
    MakerspaceMembership.objects.filter(pk=holder.pk).update(status="revoked")
    refused = _witness(client, holder.pk)
    assert refused.status_code == 400 and "active membership" in str(refused.data)
    holder.refresh_from_db()
    assert holder.witnessed_waiver_id is None


def test_witness_refuses_a_body_with_fields_exactly_400_for_staff():
    space = make_space("gm3x-waiver-body")
    manager = staff_account(space, "gm3x-waiver-body-sm", "space_manager")
    holder = member("gm3x-waiver-body", space)
    client = authenticated_client(manager)
    _put(client, space, {"version": "v1", "body": "One."})
    refused = _witness(client, holder.pk, {"membership_id": holder.pk})
    assert refused.status_code == 400
    holder.refresh_from_db()
    assert holder.witnessed_waiver_id is None


def test_a_plain_member_and_a_foreign_manager_are_refused_before_the_body_and_anonymous_is_401():
    space, other = make_space("gm3x-waiver-auth"), make_space("gm3x-waiver-auth-b")
    holder = member("gm3x-waiver-auth", space)
    foreign = staff_account(other, "gm3x-waiver-auth-b-sm", "space_manager")
    # A member of the space can see it, so publishing is the exact 403; a stranger gets the unknown-space 404.
    plain_put = _put(authenticated_client(holder.user), space, {})
    assert (plain_put.status_code, plain_put.data["code"]) == (403, "permission_denied")
    foreign_put, ghost_put = _put(authenticated_client(foreign), space, {}), authenticated_client(foreign).put(
        reverse("admin-makerspace-waiver", args=[10**9]), {}, format="json")
    assert foreign_put.status_code == ghost_put.status_code == 404 and foreign_put.data == ghost_put.data
    # Witness: no staff standing in the membership's space is the same 404 as a missing membership, body untouched.
    for actor in (holder.user, foreign):
        wit = _witness(authenticated_client(actor), holder.pk, {"junk": 1})
        assert (wit.status_code, wit.data["code"]) == (404, "not_found"), (actor.username, wit.content)
    ghost = _witness(authenticated_client(foreign), 10**9, {"junk": 1})
    assert (ghost.status_code, ghost.data["code"]) == (404, "not_found")
    anon = APIClient(HTTP_HOST="localhost")
    assert _put(anon, space, {}).status_code == 401 and _witness(anon, holder.pk).status_code == 401
    assert not MakerspaceWaiver.objects.filter(makerspace=space).exists()
