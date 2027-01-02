"""Regression tests for RBAC role filters and empty scopes."""

from types import SimpleNamespace

import pytest
from django.contrib.auth.models import AnonymousUser
from django.db.models import QuerySet
from django.utils import timezone

from apps.accounts import rbac
from apps.accounts.models import User
from apps.accounts.rbac_borrowers import scope_by_borrower
from apps.accounts.rbac_catalogue import scope_public_catalogue, scope_verified_tenant
from apps.accounts.rbac_memberships import _staff_rows
from apps.accounts.rbac_organizations import _org_scope_for_action, has_any_org_authority
from apps.accounts.rbac_roles import role_slug_filter
from apps.hardware_requests.models import HardwareRequest
from apps.inventory.models import InventoryProduct
from apps.makerspaces.models import MakerspaceMembership
from apps.organizations.models import OrganizationMakerspace
from tests.organizations.test_org_authority import grant, link, make_organization
from tests.return_helpers import make_product

from .deletion_factories import request as make_request
from .ua1_helpers import person, space, staff_row

pytestmark = pytest.mark.django_db


def test_role_slug_filter_matches_primary_or_additional_role():
    tenant = space("mut-final-role-slug")
    slug = "inventory_manager"
    primary = staff_row(person("mut-final-role-primary"), tenant, slug)
    additional = staff_row(person("mut-final-role-extra"), tenant, "handover", extra=(slug,))
    staff_row(person("mut-final-role-other"), tenant, "booking_manager")

    # The default manager only reads community rows. Leave both tracks visible
    # so the predicate itself decides which rows match.
    rows = MakerspaceMembership.all_tracks.filter(role_slug_filter(slug))
    assert set(rows.values_list("pk", flat=True)) == {primary.pk, additional.pk}


@pytest.fixture
def organization_delegate():
    tenant = space("mut-final-rbac-org-tenant")
    actor = person("mut-final-rbac-org-delegate")
    organization = make_organization("mut-final-rbac-org")
    action = rbac.Action.MANAGE_EVENTS
    link(organization, tenant, OrganizationMakerspace.Relationship.AFFILIATE)
    grant(organization, actor, [action])
    return actor, tenant, action


def test_has_any_org_authority_requires_authentication(organization_delegate):
    actor, _, _ = organization_delegate

    assert has_any_org_authority(SimpleNamespace()) is False
    assert has_any_org_authority(None) is False
    assert has_any_org_authority(AnonymousUser()) is False
    assert has_any_org_authority(actor) is True


def test_org_action_scope_returns_empty_set_without_authentication(organization_delegate):
    actor, tenant, action = organization_delegate

    for unauthenticated in (None, AnonymousUser(), SimpleNamespace()):
        result = _org_scope_for_action(unauthenticated, action)
        assert type(result) is set
        assert result == set()

    assert _org_scope_for_action(actor, action) == {tenant.pk}


def test_staff_rows_returns_empty_queryset_without_actor_pk():
    tenant = space("mut-final-staff-rows")
    actor = person("mut-final-staff-rows-actor")
    membership = staff_row(actor, tenant, "inventory_manager")

    for unsaved in (SimpleNamespace(pk=None), User()):
        rows = _staff_rows(unsaved)
        assert hasattr(rows, "filter") is True
        assert list(rows) == []

    assert list(_staff_rows(actor).values_list("pk", flat=True)) == [membership.pk]


def test_borrower_scope_requires_an_eligible_owner_and_servable_tenant(monkeypatch):
    home, other = space("mut-final-borrower-home"), space("mut-final-borrower-other")
    borrower, peer = person("mut-final-borrower-owner"), person("mut-final-borrower-peer")
    first = make_request(borrower, home)
    second = make_request(borrower, home)
    make_request(peer, home)
    make_request(borrower, other)
    queryset = HardwareRequest.objects.order_by("pk")

    rows = scope_by_borrower(AnonymousUser(), queryset, makerspace=home)
    assert isinstance(rows, QuerySet) is True
    assert list(rows) == []

    for field, value in (
        ("is_active", False),
        ("access_status", User.AccessStatus.RESTRICTED),
        ("is_tenant_dump_stub", True),
    ):
        with monkeypatch.context() as flags:
            flags.setattr(borrower, field, value)
            rows = scope_by_borrower(borrower, queryset, makerspace=home)
            assert isinstance(rows, QuerySet) is True
            assert list(rows) == []

    rows = scope_by_borrower(borrower, queryset, makerspace=home)
    assert list(rows.values_list("pk", flat=True)) == [first.pk, second.pk]

    other.archived_at = timezone.now()
    other.save(update_fields=["archived_at"])
    rows = scope_by_borrower(borrower, queryset, makerspace=other)
    assert isinstance(rows, QuerySet) is True
    assert list(rows) == []


@pytest.fixture
def catalogue_rows():
    home, other = space("mut-final-catalogue-home"), space("mut-final-catalogue-other")
    local = make_product(home)
    make_product(other)
    return home, other, local


def test_public_catalogue_returns_empty_queryset_when_disabled(catalogue_rows):
    home, _, local = catalogue_rows
    queryset = InventoryProduct.objects.all()

    home.public_inventory_enabled = False
    rows = scope_public_catalogue(queryset, home)
    assert isinstance(rows, QuerySet) is True
    assert list(rows) == []

    home.public_inventory_enabled = True
    rows = scope_public_catalogue(queryset, home)
    assert list(rows.values_list("pk", flat=True)) == [local.pk]


def test_verified_tenant_scope_requires_servability_for_instance_and_id(catalogue_rows):
    home, other, local = catalogue_rows
    other.archived_at = timezone.now()
    other.save(update_fields=["archived_at"])
    queryset = InventoryProduct.objects.all()

    for tenant in (other, other.pk):
        rows = scope_verified_tenant(queryset, tenant)
        assert isinstance(rows, QuerySet) is True
        assert list(rows) == []

    for tenant in (home, home.pk):
        rows = scope_verified_tenant(queryset, tenant)
        assert list(rows.values_list("pk", flat=True)) == [local.pk]
