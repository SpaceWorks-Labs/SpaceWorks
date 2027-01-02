"""Catalogue/action census and an explicit guard against calling it route proof."""
from copy import copy
from types import SimpleNamespace

import pytest
from django.db import connection, transaction
from rest_framework.exceptions import PermissionDenied

from apps.accounts import rbac
from apps.admin_api.permissions import active_user, require_action
from apps.admin_api.views_inventory_products import InventoryListCreateView
from apps.makerspaces.role_catalog import ROLE_CATALOG
from tests.census.inventory_census_D07 import operations, role_subject, staff
from tests.census.fixtures_census_D02 import seed_context
from tests.fixed_roles.helpers import staff_account
from tests.fixed_roles.test_role_access_matrix import IMPLIED_FOR, STORED
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.modules.test_switch_matrix_objects_rest_support import _no_write

pytestmark = [pytest.mark.django_db, pytest.mark.area_auth, pytest.mark.area_tenancy]
ACTIONS = tuple(sorted({value for name, value in vars(rbac.Action).items()
                        if name.isupper() and isinstance(value, str)}))


@pytest.fixture(scope="module")
def role_world(django_db_setup, django_db_blocker):
    with django_db_blocker.unblock(), seed_context():
        home = live_space("d07-role-home", MODULE_KEYS)
        away = live_space("d07-role-away", MODULE_KEYS)
        actors = {role.slug: staff_account(home, "d07-" + role.slug, role.slug) for role in ROLE_CATALOG}
        yield SimpleNamespace(home=home, away=away, actors=actors)
        transaction.set_rollback(True)


@pytest.mark.parametrize("role", ROLE_CATALOG, ids=lambda role: role.slug)
@pytest.mark.parametrize("action", ACTIONS)
def test_each_role_has_exact_reviewed_grants_and_no_foreign_authority(role, action, role_world):
    from apps.audit.models import AuditLog
    from apps.makerspaces.models import Makerspace

    actor = role_world.actors[role.slug]
    expected = action in (STORED[role.slug] | IMPLIED_FOR.get(role.slug, set()))
    before = AuditLog.objects.count()
    with connection.execute_wrapper(_no_write):
        assert rbac.can(actor, action, role_world.home.pk) is expected
        assert rbac.can(actor, action, role_world.away.pk) is False
        assert list(rbac.scope_by_action(actor, action, Makerspace.objects.all(), field="pk")
                    .values_list("pk", flat=True)) == ([role_world.home.pk] if expected else [])
        if expected:
            assert require_action(actor, action, role_world.home.pk) is None
        else:
            with pytest.raises(PermissionDenied) as refused:
                require_action(actor, action, role_world.home.pk)
            assert (refused.value.status_code, refused.value.get_codes()) == (403, "permission_denied")
        with pytest.raises(PermissionDenied) as foreign:
            require_action(actor, action, role_world.away.pk)
        assert (foreign.value.status_code, foreign.value.get_codes()) == (403, "permission_denied")
    assert AuditLog.objects.count() == before


@pytest.mark.parametrize("role", ROLE_CATALOG, ids=lambda role: role.slug)
@pytest.mark.parametrize("state", ["restricted", "suspended"])
def test_every_role_is_refused_by_staff_permission_when_restricted(role, state, role_world):
    from apps.audit.models import AuditLog

    # Account liveness belongs to authentication/IsActiveStaff; can() resolves
    # role grants. Exercise the real view's permission, keeping that distinction.
    actor = copy(role_world.actors[role.slug])
    actor.access_status = state
    request = SimpleNamespace(user=actor, authenticators=[])
    before = AuditLog.objects.count()
    with connection.execute_wrapper(_no_write):
        assert active_user(actor) is False
        with pytest.raises(PermissionDenied) as refused:
            InventoryListCreateView().check_permissions(request)
        assert (refused.value.status_code, refused.value.get_codes()) == (403, "permission_denied")
    assert AuditLog.objects.count() == before


def test_new_role_or_action_cannot_escape_the_independent_oracle():
    assert {role.slug for role in ROLE_CATALOG} == set(STORED)
    assert set(ACTIONS) == set(rbac.ALL_ACTIONS)
    for role in ROLE_CATALOG:
        assert set(role.granted_actions) == STORED[role.slug]
        assert rbac.expand_implied_actions(role.granted_actions) == STORED[role.slug] | IMPLIED_FOR.get(role.slug, set())


def test_every_staff_operation_needs_a_reviewed_http_role_case(record_property):
    # Inferring an action from a path/name, or asking can() about it, cannot prove
    # which action the handler must enforce. The generated role matrix declares
    # independent policies and verifies their implementation over real HTTP;
    # an unpreparable or mismatching operation fails there, never here as a pass.
    from tests.census.test_badge_print_roles_census_D07 import BADGE_PRINT_ROLE_CASES
    from tests.census.test_event_staff_roles_census_D07 import EVENT_STAFF_ROLE_CASES
    from tests.census.test_lending_money_roles_census_D07 import LENDING_MONEY_ROLE_CASES
    from tests.census.test_member_desk_roles_census_D07 import MEMBER_DESK_ROLE_CASES
    from tests.census.test_event_sponsor_roles_census_D07 import SPONSOR_ROLE_CASES
    from tests.census.test_machine_quiz_roles_census_D07 import MACHINE_QUIZ_ROLE_CASES
    from tests.census.test_related_census_D07 import ROLE_HTTP_CASES
    from tests.census.test_report_export_roles_census_D07 import REPORT_ROLE_CASES
    from tests.census.test_role_matrix_census_D07 import ROLE_MATRIX_CASES
    from tests.census.test_screen_privacy_roles_census_D07 import SCREEN_PRIVACY_ROLE_CASES

    subjects = [op for op in operations() if role_subject(op)]
    live = {op.key for op in subjects}
    dedicated = (REPORT_ROLE_CASES | MACHINE_QUIZ_ROLE_CASES | SPONSOR_ROLE_CASES
                 | SCREEN_PRIVACY_ROLE_CASES | BADGE_PRINT_ROLE_CASES
                 | EVENT_STAFF_ROLE_CASES | LENDING_MONEY_ROLE_CASES | MEMBER_DESK_ROLE_CASES)
    dedicated_ops = [op for op in subjects if (op.bare_name, op.method) in dedicated]
    assert {(op.bare_name, op.method) for op in dedicated_ops} == dedicated
    assert len(dedicated_ops) == len(dedicated), "Aliases need separate role probes"
    dedicated_cases = {op.key for op in dedicated_ops}
    assert set(ROLE_HTTP_CASES) - live == set(), "Stale role HTTP case"
    assert len(set(ROLE_HTTP_CASES) | ROLE_MATRIX_CASES | dedicated_cases) == (
        len(ROLE_HTTP_CASES) + len(ROLE_MATRIX_CASES) + len(dedicated_cases)
    ), "One reviewed case per operation"
    missing = live - set(ROLE_HTTP_CASES) - ROLE_MATRIX_CASES - dedicated_cases
    # pytest truncates the set; keep the exact counts and the full list in JUnit.
    record_property("D07_staff_operations", len(live))
    record_property("D07_role_http_cases", len(set(ROLE_HTTP_CASES)))
    record_property("D07_role_matrix_cases", len(ROLE_MATRIX_CASES))
    record_property("D07_dedicated_role_cases", len(dedicated_cases))
    record_property("D07_missing_role_http_cases", sorted(missing))
    assert missing == set(), "D07 still needs handler-level role cases:\n" + "\n".join(
        f"  {method} {path} ({name})" for name, method, path in sorted(missing))
