"""Registry-derived role power set, with independent reviewed grants as the oracle."""
from copy import copy
from itertools import combinations
from types import SimpleNamespace

import pytest
from django.db import connection

from apps.accounts import rbac
from apps.accounts.models import User
from apps.makerspaces.models import Makerspace, MakerspaceMembership
from apps.makerspaces.role_catalog import COMBINABLE_ROLE_SLUGS, ROLE_CATALOG
from tests.fixed_roles.helpers import assign_builtin_roles
from tests.fixed_roles.test_role_access_matrix import IMPLIED_FOR, STORED
from tests.modules.test_switch_matrix_objects_rest_support import _no_write

pytestmark = [pytest.mark.django_db, pytest.mark.area_auth, pytest.mark.area_tenancy]


def role_sets():
    combinable = sorted(COMBINABLE_ROLE_SLUGS)
    return ([(row.slug,) for row in ROLE_CATALOG if not row.combinable]
            + [group for size in range(1, len(combinable) + 1)
               for group in combinations(combinable, size)])


def reviewed_actions(group):
    return set().union(*(STORED[slug] | IMPLIED_FOR.get(slug, set()) for slug in group))


def test_every_legal_role_union_and_revocation_has_exact_actions_without_writes():
    assert {row.slug for row in ROLE_CATALOG} == set(STORED), "a new role needs independently reviewed grants"
    assert COMBINABLE_ROLE_SLUGS == {row.slug for row in ROLE_CATALOG if row.combinable}
    space = Makerspace.objects.create(name="Role census", slug="r3a-role-census")
    actor = User.objects.create_user(username="r3a-role-census", access_status="active")
    base = assign_builtin_roles(actor, space, "inventory_manager")
    roles = {role.slug: role for role in space.roles.all()}
    expected_sets = set(role_sets())
    assert len(expected_sets) == 2 ** len(COMBINABLE_ROLE_SLUGS) - 1 + sum(not row.combinable for row in ROLE_CATALOG)
    visited = set()
    # Exercise the object resolver with real seeded roles and a prefetched role graph.
    # No hundreds of synthetic users or repeated schema/URL setup are needed.
    with connection.execute_wrapper(_no_write):
        for group in sorted(expected_sets):
            row = copy(base)
            row.assigned_role = roles[group[0]]
            row.role = row.assigned_role.legacy_role or "custom"
            row.track = "community" if group == ("member",) else "staff"
            row._prefetched_objects_cache = {"additional_roles": [
                SimpleNamespace(role=roles[slug], role_id=roles[slug].pk) for slug in group[1:]
            ]}
            expected = reviewed_actions(group)
            actual = rbac.actions_for_membership(row)
            assert actual == expected, group
            assert actual <= set(rbac.ALL_ACTIONS), group
            assert actual & set(rbac.ROLE_FORBIDDEN_ACTIONS) == set(), group
            row.status = "revoked"
            assert rbac.actions_for_membership(row) == set(), group
            visited.add(group)
    assert visited == expected_sets
    assert MakerspaceMembership.all_tracks.filter(user=actor).count() == 1
    base.refresh_from_db()
    assert (base.assigned_role.slug, base.status) == ("inventory_manager", "active")


def test_every_action_sql_scope_matches_each_builtin_and_excludes_foreign_space():
    home = Makerspace.objects.create(name="Home", slug="r3a-role-home")
    away = Makerspace.objects.create(name="Away", slug="r3a-role-away")
    expected_actions = {value for name, value in vars(rbac.Action).items()
                        if name.isupper() and isinstance(value, str)}
    assert expected_actions == set(rbac.ALL_ACTIONS)
    visited = set()
    for definition in ROLE_CATALOG:
        actor = User.objects.create_user(username="r3a-sql-" + definition.slug, access_status="active")
        assign_builtin_roles(actor, home, definition.slug)
        expected = reviewed_actions((definition.slug,))
        assert rbac.effective_actions(actor, home.pk) == expected
        assert rbac.effective_actions(actor, away.pk) == set()
        for action in sorted(expected_actions):
            allowed = action in expected
            assert rbac.can(actor, action, home.pk) is allowed
            assert rbac.can(actor, action, away.pk) is False
            scope = rbac.scope_by_action(actor, action, Makerspace.objects.all(), field="pk")
            assert list(scope.values_list("pk", flat=True)) == ([home.pk] if allowed else [])
            visited.add((definition.slug, action))
    assert visited == {(row.slug, action) for row in ROLE_CATALOG for action in expected_actions}
