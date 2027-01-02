"""GAP-LEND2 (decisions 1150/1169): the guest-pass desk sale and waiver routes x every catalogue role x closed states,
plus the retired guest-certification revoke tombstone.

Authority is `manage_members` (views_guest_passes docstring). A refused role posts an INVALID body, so a 400 would prove
the route validated before it authorized. Closed states: an archived product cannot be sold, a revoked pass takes no waiver.
"""
import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.makerspaces.models import DayPassProduct, GuestPass, MakerspaceWaiver
from apps.makerspaces.role_catalog import ROLE_BY_SLUG, ROLE_CATALOG
from tests.fixed_roles.helpers import staff_account
from tests.hardware_requests.test_cross_audit_roles_cx9_wp1 import role_client
from tests.makerspaces.guest_invite_help import known_here
from tests.makerspaces.test_guest_pass_api import _on
from tests.makerspaces.test_membership_j1 import user
from tests.return_helpers import authenticated_client, make_space

pytestmark = pytest.mark.django_db
ROLES = [pytest.param(role, id=role.slug) for role in ROLE_CATALOG]


def allowed(role):
    return "manage_members" in ROLE_BY_SLUG[role.slug].granted_actions


def space_for(slug):
    space = make_space(slug.replace("_", "-")[:40])
    _on(space)
    return space


def issued_pass(space, tag):
    manager = authenticated_client(staff_account(space, f"gl2-gp-mgr-{tag}"[:40], "space_manager"))
    guest = known_here(space, user(f"gl2-gp-guest-{tag}"[:40]))
    created = manager.post(reverse("admin-guest-passes", args=[space.pk]), {"holder_email": guest.email}, format="json")
    assert created.status_code == 201
    return manager, created.json()["id"], guest


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("role", ROLES)
def test_every_catalogue_role_gets_exactly_its_authority_on_the_desk_sale(role, native):
    space = space_for(f"gl2-sale-{role.slug}")
    product = DayPassProduct.objects.create(makerspace=space, name="Free day", amount=0)
    guest = known_here(space, user(f"gl2-sale-guest-{role.slug}"[:40]))
    actor = staff_account(space, f"gl2-sale-act-{role.slug}"[:40], role.slug)
    client = role_client(actor, space, native, role.slug == "member")
    url = reverse("admin-guest-pass-sale", args=[space.pk])
    audits = AuditLog.objects.count()
    response = client.post(url, {"holder_email": guest.email, "product_id": product.pk} if allowed(role) else {}, format="json")
    if allowed(role):
        assert response.status_code == 201, response.data
        assert GuestPass.objects.filter(makerspace=space, holder=guest, kind="day").count() == 1
        return
    assert response.status_code == 403, (role.slug, response.data)
    assert not GuestPass.objects.filter(makerspace=space).exists() and AuditLog.objects.count() == audits


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("role", ROLES)
def test_every_catalogue_role_gets_exactly_its_authority_on_the_desk_waiver(role, native):
    space = space_for(f"gl2-waiver-{role.slug}")
    MakerspaceWaiver.objects.create(makerspace=space, body="Rules", version="v1", is_active=True)
    _, pass_id, _ = issued_pass(space, role.slug)
    actor = staff_account(space, f"gl2-waiver-act-{role.slug}"[:40], role.slug)
    client = role_client(actor, space, native, role.slug == "member")
    audits = AuditLog.objects.count()
    response = client.post(reverse("admin-guest-pass-waiver", args=[space.pk, pass_id]), {}, format="json")
    row = GuestPass.objects.get(pk=pass_id)
    if allowed(role):
        assert response.status_code == 200, response.data
        assert (row.waiver_version, row.waiver_accepted_at is not None) == ("v1", True)
        return
    assert response.status_code == 403, (role.slug, response.data)
    assert row.waiver_accepted_at is None and AuditLog.objects.count() == audits


def test_anonymous_is_refused_on_the_desk_sale_and_waiver():
    space = space_for("gl2-gp-anon")
    _, pass_id, _ = issued_pass(space, "anon")
    for name, args in (("admin-guest-pass-sale", [space.pk]), ("admin-guest-pass-waiver", [space.pk, pass_id])):
        assert APIClient().post(reverse(name, args=args), {}, format="json").status_code == 401


def test_a_foreign_pass_and_a_missing_pass_get_the_same_404_on_the_desk_waiver():
    mine, theirs = space_for("gl2-gp-mine"), space_for("gl2-gp-theirs")
    _, foreign_id, _ = issued_pass(theirs, "foreign")
    manager = authenticated_client(staff_account(mine, "gl2-gp-mine-mgr", "space_manager"))
    foreign = manager.post(reverse("admin-guest-pass-waiver", args=[mine.pk, foreign_id]), {}, format="json")
    missing = manager.post(reverse("admin-guest-pass-waiver", args=[mine.pk, foreign_id + 100000]), {}, format="json")
    assert (foreign.status_code, foreign.json()) == (missing.status_code, missing.json()) and foreign.status_code == 404
    assert GuestPass.objects.get(pk=foreign_id).waiver_accepted_at is None


def test_a_revoked_pass_takes_no_waiver_and_a_live_one_takes_it_once_per_version():
    space = space_for("gl2-waiver-states")
    MakerspaceWaiver.objects.create(makerspace=space, body="Rules", version="v1", is_active=True)
    manager, pass_id, _ = issued_pass(space, "states")
    url = reverse("admin-guest-pass-waiver", args=[space.pk, pass_id])
    assert manager.post(url, {}, format="json").status_code == 200
    assert manager.post(reverse("admin-guest-pass-revoke", args=[space.pk, pass_id]), {"reason": "x"}, format="json").status_code == 200
    stamped_at = GuestPass.objects.get(pk=pass_id).waiver_accepted_at
    audits = AuditLog.objects.filter(action="membership.guest_pass_waiver_stamped").count()
    closed = manager.post(url, {}, format="json")
    assert (closed.status_code, closed.json()["code"]) == (400, "pass_not_live")
    assert GuestPass.objects.get(pk=pass_id).waiver_accepted_at == stamped_at
    assert AuditLog.objects.filter(action="membership.guest_pass_waiver_stamped").count() == audits


def test_an_archived_or_inactive_product_cannot_be_sold_and_nothing_is_written():
    space = space_for("gl2-sale-states")
    manager = authenticated_client(staff_account(space, "gl2-sale-states-mgr", "space_manager"))
    guest = known_here(space, user("gl2-sale-states-guest"))
    live = DayPassProduct.objects.create(makerspace=space, name="Live", amount=0)
    from django.utils import timezone
    archived = DayPassProduct.objects.create(makerspace=space, name="Gone", amount=0, archived_at=timezone.now())
    inactive = DayPassProduct.objects.create(makerspace=space, name="Off", amount=0, is_active=False)
    url = reverse("admin-guest-pass-sale", args=[space.pk])
    audits = AuditLog.objects.count()
    for product in (archived, inactive):
        refused = manager.post(url, {"holder_email": guest.email, "product_id": product.pk}, format="json")
        assert (refused.status_code, refused.json()["code"]) == (404, "product_unavailable")
    assert not GuestPass.objects.filter(makerspace=space).exists() and AuditLog.objects.count() == audits
    sold = manager.post(url, {"holder_email": guest.email, "product_id": live.pk}, format="json")
    assert sold.status_code == 201 and GuestPass.objects.filter(makerspace=space, product=live).count() == 1


@pytest.mark.parametrize("who", ["anonymous", "member", "space_manager"])
def test_guest_certification_revoke_is_a_410_tombstone_for_every_caller_and_writes_nothing(who):
    space = space_for(f"gl2-cert-{who}".replace("_", "-"))
    client = APIClient() if who == "anonymous" else authenticated_client(staff_account(space, f"gl2-cert-{who}", who))
    audits = AuditLog.objects.count()
    for body in ({}, {"reason": "x"}):
        response = client.post(reverse("admin-guest-certification-revoke", args=[1]), body, format="json")
        assert (response.status_code, response.data["code"]) == (410, "certifications_retired")
    assert AuditLog.objects.count() == audits
