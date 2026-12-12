"""Owner/setup/control/console links share a last slot and retain inactive links."""
from itertools import combinations

import pytest
from django.contrib.admin import AdminSite
from django.test import RequestFactory
from django.utils import timezone
from rest_framework.exceptions import APIException

from apps.audit.models import AuditLog
from apps.managed_hosting.extra_quotas import extra_used
from apps.organizations.admin_links import OrganizationMakerspaceAdmin
from apps.organizations.models import Organization, OrganizationMakerspace
from apps.organizations.services_console import change_link
from apps.organizations.services_owner import assign_owner_organization, bootstrap_owner_organization
from tests.limits_0120.creator_races_cx7 import race_creators
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes
from tests.r2_superadmin_local.helpers import superadmin
from tests.return_helpers import make_space

pytestmark = [pytest.mark.django_db, pytest.mark.area_organizations]
KINDS = ("owner", "bootstrap", "control", "console")
# Owner and bootstrap each require the unique owner slot; their loser has an
# owner conflict, rather than a quota error. Test that distinct invariant below.
PAIRS = [pair for pair in combinations(KINDS, 2) if pair != ("owner", "bootstrap")]


def setup(kinds, limit=1):
    space = make_space("wp4-org-creators")
    space.resource_limit_overrides = {"organizations_linked": limit}
    space.save(update_fields=["resource_limit_overrides"])
    root = superadmin("wp4-link-root")
    commands = []
    for index, kind in enumerate(kinds):
        org = Organization.objects.create(name="WP4 linked " + str(index),
            slug="wp4-link-" + str(index), review_status="approved")
        if kind == "owner":
            commands.append(lambda org=org: assign_owner_organization(root, space.pk, organization_id=org.pk))
        elif kind == "bootstrap":
            commands.append(lambda: bootstrap_owner_organization(root, space.pk, new_name="WP4 setup owner"))
        elif kind == "control":
            request = RequestFactory().post("/control/")
            request.user = root
            row = OrganizationMakerspace(organization=org, makerspace=space, relationship="affiliate")
            admin = OrganizationMakerspaceAdmin(OrganizationMakerspace, AdminSite())
            commands.append(lambda row=row: admin.save_model(request, row, None, False))
        else:
            commands.append(lambda org=org: change_link(root, org.pk, space.pk, relationship="manager"))
    return space, root, commands


def snapshot():
    return (list(Organization.objects.order_by("pk").values()),
            list(OrganizationMakerspace.objects.order_by("pk").values()), AuditLog.objects.count())


@pytest.mark.parametrize("first,second", PAIRS)
@pytest.mark.parametrize("reverse_order", [False, True])
def test_every_mixed_link_creator_preserves_max_next_and_audit(first, second, reverse_order, settings):
    settings.MANAGED_PLANS_ENABLED = False
    space, _, commands = setup((first, second))
    if reverse_order:
        commands.reverse()
    commands[0]()
    before = snapshot()
    # Bootstrap may create an organization before checking the quota. Its whole
    # transaction must roll back, so compare the full organization table too.
    with pytest.raises(APIException) as caught:
        commands[1]()
    assert (caught.value.status_code, str(caught.value.detail["code"])) == (409, "organizations_linked_quota_reached")
    assert snapshot() == before
    assert extra_used(space, "organizations_linked") == 1
    assert AuditLog.objects.filter(action="organization.link_created", makerspace=space).count() == 1


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("first,second", PAIRS)
def test_mixed_link_creators_race_on_same_tenant_root(first, second, settings):
    settings.MANAGED_PLANS_ENABLED = False
    space, _, commands = setup((first, second))
    assert race_creators(lambda index: commands[index]()) == [
        (201, "created"), (409, "organizations_linked_quota_reached")]
    assert extra_used(space, "organizations_linked") == 1
    assert AuditLog.objects.filter(action="organization.link_created", makerspace=space).count() == 1


@pytest.mark.parametrize("kind", KINDS)
def test_zero_link_capacity_restores_without_an_orphan_organization(kind, settings):
    settings.MANAGED_PLANS_ENABLED = False
    space, _, commands = setup((kind,), limit=0)
    before = snapshot()
    with pytest.raises(APIException) as caught:
        commands[0]()
    assert (caught.value.status_code, str(caught.value.detail["code"])) == (409, "organizations_linked_quota_reached")
    assert snapshot() == before
    space.resource_limit_overrides = {"organizations_linked": 1}
    space.save(update_fields=["resource_limit_overrides"])
    commands[0]()
    assert extra_used(space, "organizations_linked") == 1
    assert AuditLog.objects.filter(action="organization.link_created", makerspace=space).count() == 1


@pytest.mark.parametrize("state", ["inactive", "archived"])
def test_inactive_or_archived_links_still_count_and_restore_without_new_slot(state, settings):
    settings.MANAGED_PLANS_ENABLED = False
    space, root, commands = setup(("console", "console"))
    row = commands[0]()
    before_link = OrganizationMakerspace.objects.get(pk=row.pk)
    if state == "inactive":
        Organization.objects.filter(pk=row.organization_id).update(is_active=False)
    else:
        type(space).objects.filter(pk=space.pk).update(archived_at=timezone.now())
    assert extra_used(space, "organizations_linked") == 1
    Organization.objects.filter(pk=row.organization_id).update(is_active=True)
    type(space).objects.filter(pk=space.pk).update(archived_at=None)
    # A relationship edit consumes no second slot and a replay emits no audit.
    changed = change_link(root, row.organization_id, space.pk, relationship="affiliate")
    assert changed.pk == before_link.pk
    before = snapshot()
    with no_domain_writes():
        same = change_link(root, row.organization_id, space.pk, relationship="affiliate")
    assert same.pk == before_link.pk
    assert snapshot() == before
    with pytest.raises(APIException) as caught:
        commands[1]()
    assert (caught.value.status_code, str(caught.value.detail["code"])) == (409, "organizations_linked_quota_reached")
    assert extra_used(space, "organizations_linked") == 1
    assert AuditLog.objects.filter(action="organization.link_updated", target_id=str(row.pk)).count() == 1


def test_owner_assignment_and_bootstrap_preserve_unique_owner_at_available_capacity(settings):
    settings.MANAGED_PLANS_ENABLED = False
    space, _, commands = setup(("owner", "bootstrap"), limit=2)
    commands[0]()
    before = snapshot()
    with no_domain_writes(), pytest.raises(APIException) as caught:
        commands[1]()
    assert (caught.value.status_code, str(caught.value.detail["code"])) == (409, "organization_conflict")
    assert snapshot() == before
    assert OrganizationMakerspace.objects.filter(makerspace=space, relationship="owner").count() == 1
