"""Decision 572: every action/link kind uses action scope, never person identity."""
import pytest

from apps.accounts import rbac
from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.makerspaces.models import MakerspaceMembership
from apps.makerspaces.module_registry import MODULE_KEYS, core_module_keys
from apps.organizations import governance
from apps.organizations.models import Organization, OrganizationMakerspace, OrganizationMembership
from tests.modules.switch_matrix_helpers import live_space
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes, switch

pytestmark = [pytest.mark.django_db, pytest.mark.area_organizations]
ACTIONS = tuple(sorted(rbac.ALL_ACTIONS))


def implied(action):
    """Interpret the implication registry independently of the production resolver."""
    result = {action} if action in rbac.ORGANIZATION_GRANTABLE_ACTIONS else set()
    while True:
        expanded = result | set().union(*(rbac.IMPLIED_ACTIONS.get(a, set()) for a in result))
        if expanded == result:
            return result
        result = expanded


def world():
    org = Organization.objects.create(name="Census organization", slug="census-org")
    spaces = [live_space("census-" + relationship, MODULE_KEYS)
              for relationship in OrganizationMakerspace.Relationship.values]
    OrganizationMakerspace.objects.bulk_create([
        OrganizationMakerspace(organization=org, makerspace=space, relationship=relationship)
        for space, relationship in zip(spaces, OrganizationMakerspace.Relationship.values, strict=True)])
    foreign = live_space("census-unlinked", MODULE_KEYS)
    actor = User.objects.create_user(username="census-org-person", access_status="active")
    member = OrganizationMembership.objects.create(organization=org, user=actor,
        governance_actions=sorted(governance.GOVERNANCE_ACTIONS))
    return org, spaces, foreign, actor, member


def retained():
    return (list(Organization.objects.order_by("pk").values()),
            list(OrganizationMakerspace.objects.order_by("pk").values()),
            list(OrganizationMembership.objects.order_by("pk").values()),
            list(MakerspaceMembership.all_tracks.order_by("pk").values()),
            list(AuditLog.objects.order_by("pk").values()))


@pytest.mark.parametrize("status", OrganizationMembership.Status.values)
def test_every_stored_action_and_relationship_has_exact_effective_and_query_scope(status):
    org, spaces, foreign, actor, member = world()
    all_links = {space.pk for space in spaces}
    assert ACTIONS == tuple(sorted(value for key, value in vars(rbac.Action).items()
                                  if key.isupper() and isinstance(value, str)))
    assert set(rbac.IMPLIED_ACTIONS) <= set(ACTIONS)
    visited = set()
    for action in ACTIONS:
        OrganizationMembership.objects.filter(pk=member.pk).update(granted_actions=[action], status=status)
        before = retained()
        expected = implied(action) if status == "active" else set()
        with no_domain_writes():
            for space in spaces:
                assert rbac.effective_actions(actor, space.pk) == expected
                assert rbac.can(actor, action, space.pk) is (action in expected)
                assert rbac._membership_for(actor, space.pk) is None
                assert rbac.membership_role(actor, space.pk) is None
                assert rbac.is_space_manager_identity(actor, space.pk) is False
            assert rbac.effective_actions(actor, foreign.pk) == set()
            assert rbac.can(actor, action, foreign.pk) is False
            scope = all_links if action in expected else set()
            assert rbac.makerspaces_for_action(actor, action) == scope
            assert set(rbac.scope_by_action(actor, action, OrganizationMakerspace.objects.all())
                       .values_list("makerspace_id", flat=True)) == scope
            assert rbac.resolve_scope(actor) == set()
            assert list(rbac.scope_by_makerspace(actor, OrganizationMakerspace.objects.all())) == []
        assert retained() == before
        visited.add(action)
    assert visited == set(ACTIONS), "A newly registered action needs the complete scope contract"


@pytest.mark.parametrize("key", sorted(MODULE_KEYS - set(core_module_keys())))
def test_every_optional_module_keeps_global_governance_and_grants_without_mirroring(key):
    org, spaces, _, actor, member = world()
    OrganizationMembership.objects.filter(pk=member.pk).update(
        granted_actions=sorted(rbac.ORGANIZATION_GRANTABLE_ACTIONS))
    expected = set().union(*(implied(a) for a in rbac.ORGANIZATION_GRANTABLE_ACTIONS))
    before = retained()
    space = spaces[0]
    original = None
    for phase in ("on", "off", "restored"):
        if phase == "off":
            original = switch(space, key)
        elif phase == "restored":
            switch(space, key, original=original)
        with no_domain_writes():
            assert governance.actions_for(actor, org) == set(governance.GOVERNANCE_ACTIONS)
            assert rbac.effective_actions(actor, space.pk) == expected
            assert rbac.resolve_scope(actor) == set()
            assert MakerspaceMembership.all_tracks.filter(user=actor).count() == 0
        assert retained() == before


@pytest.mark.parametrize("native", [False, True])
def test_all_grants_are_inert_for_native_or_suspended_organization(native):
    org, spaces, _, actor, member = world()
    OrganizationMembership.objects.filter(pk=member.pk).update(
        granted_actions=sorted(rbac.ORGANIZATION_GRANTABLE_ACTIONS))
    if native:
        actor.native_device_session = True
    else:
        org.is_active = False
        org.save(update_fields=["is_active"])
    before = retained()
    with no_domain_writes():
        assert governance.actions_for(actor, org) == set()
        for space in spaces:
            assert rbac.effective_actions(actor, space.pk) == set()
        for action in ACTIONS:
            assert rbac.makerspaces_for_action(actor, action) == set()
        assert rbac.resolve_scope(actor) == set()
    assert retained() == before
