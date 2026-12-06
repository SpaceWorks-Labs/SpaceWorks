"""Decision 1064: the round-13 harness pieces (any_except kind, per-route policy keys, non-role routes, org contracts)."""
import pytest

pytestmark = [pytest.mark.area_auth, pytest.mark.area_tenancy]


def _held(slug):
    from tests.fixed_roles.test_role_access_matrix import IMPLIED_FOR, STORED
    return frozenset(STORED[slug] | IMPLIED_FOR.get(slug, set()))


def _row(*actions):
    return frozenset({("any_except", tuple(actions))})


def test_any_except_refuses_the_handover_desk_even_though_it_holds_a_listed_action():
    from tests.census.adapters.d07_authority import ADMITTED, REFUSED, verdict
    row = _row("manage_members", "view_inventory", "refuse_handout_only")
    assert "view_inventory" in _held("handover")  # an `any` row would call the desk admitted
    assert verdict(row, "handover", _held("handover")) == REFUSED
    assert verdict(row, "space_manager", _held("space_manager")) == ADMITTED
    assert verdict(row, "inventory_manager", _held("inventory_manager")) == ADMITTED
    assert verdict(row, "event_manager", _held("event_manager")) == REFUSED  # no listed action
    assert verdict(row, "member", frozenset()) == REFUSED


def test_any_except_machine_only_refuses_the_scoped_machine_manager_despite_implied_printing():
    from tests.census.adapters.d07_authority import ADMITTED, REFUSED, verdict
    row = _row("view_inventory", "manage_printing", "manage_makerspace", "refuse_handout_only", "refuse_machine_only")
    assert "manage_printing" in _held("machine_manager")  # manage_machines implies it
    assert verdict(row, "machine_manager", _held("machine_manager")) == REFUSED
    assert verdict(row, "space_manager", _held("space_manager")) == ADMITTED
    assert verdict(row, "handover", _held("handover")) == REFUSED


def test_any_except_hide_answers_the_counter_role_404_before_any_action_gate():
    from tests.census.adapters.d07_authority import ADMITTED, HIDDEN, REFUSED, verdict
    row = _row("view_finance", "manage_shop", "hide_handout_only")
    assert verdict(row, "handover", _held("handover")) == HIDDEN  # holds none of the listed actions, still 404
    assert verdict(row, "space_manager", _held("space_manager")) == ADMITTED
    assert verdict(row, "technician", _held("technician")) == REFUSED


def test_any_except_needs_a_passed_action_and_every_named_question_in_the_log():
    from tests.census.adapters.d07_authority import ALL, FILTER, verify_policy
    from tests.census.adapters.d07_kinds_r13 import HANDOUT_LOG, MACHINE_LOG
    row = tuple(_row("manage_members", "view_inventory", "refuse_handout_only", "refuse_machine_only"))
    asked = [(HANDOUT_LOG, frozenset(), True), (MACHINE_LOG, frozenset(), True)]
    verify_policy(row, [(ALL, frozenset({"manage_members"}), True), *asked])
    verify_policy(row, [(FILTER, frozenset({"view_inventory"}), True, None), *asked])
    for log in ([(ALL, frozenset({"manage_members"}), True), asked[0]],  # the machine-only question never asked
                [(ALL, frozenset({"manage_members"}), False), *asked],  # the action check failed
                [(ALL, frozenset({"edit_inventory"}), True), *asked],  # a different action passed
                asked):
        with pytest.raises(AssertionError, match="omitted reviewed authority checks"):
            verify_policy(row, log)


def test_any_except_composes_with_a_legacy_clause_so_the_legacy_refusal_decides_first():
    from tests.census.adapters.d07_authority import ADMITTED, REFUSED, verdict
    row = frozenset({("any_except", ("view_inventory", "refuse_handout_only")), ("all", frozenset({"manage_makerspace"}))})
    assert verdict(row, "space_manager", _held("space_manager")) == ADMITTED
    assert verdict(row, "inventory_manager", _held("inventory_manager")) == REFUSED  # lacks the `all` action


def test_catalogue_report_actions_are_pinned_to_the_registry_union():
    from apps.operations.report_registry import REPORT_DEFINITIONS
    from apps.operations.report_types import definition_actions
    from apps.payments.finance_scope import DOMAIN_ACTIONS
    from tests.census.role_contracts_r13_01_census_D07 import FINANCE_AREA_ACTIONS, REPORT_ACTIONS
    live = {action for definition in REPORT_DEFINITIONS if not definition.platform_only
            for action in definition_actions(definition)}
    assert set(REPORT_ACTIONS) == live, "ReportCatalogView's reviewed union drifted from the report registry"
    assert set(FINANCE_AREA_ACTIONS) == {"view_finance", *DOMAIN_ACTIONS.values()}


@pytest.mark.django_db
def test_the_handout_oracle_equals_the_product_predicate_for_every_catalogue_role():
    from apps.accounts import rbac
    from apps.makerspaces.role_catalog import ROLE_CATALOG
    from tests.census.adapters.d07_kinds_r13 import handout_only
    from tests.census.fixtures_census_D02 import seed_context
    from tests.fixed_roles.helpers import staff_account
    from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space

    with seed_context():
        home = live_space("d07-r13-oracle", MODULE_KEYS)
        for role in ROLE_CATALOG:
            actor = staff_account(home, "d07-r13-" + role.slug, role.slug)
            held = rbac.effective_actions(actor, home.pk)
            assert handout_only(held) is rbac.is_handout_only(actor, home.pk), role.slug
            assert set(held) == set(_held(role.slug)), role.slug
        from django.db import transaction
        transaction.set_rollback(True)


def test_route_policy_keys_are_live_and_never_shadow_or_duplicate_a_class_row():
    from tests.census.adapters.d07_authority import REVIEWED_POLICY, route_key
    from tests.census.inventory_census_D07 import operations
    from tests.census.role_contracts_r13_census_D07 import ROUTE_POLICY
    live = {route_key(op) for op in operations() if op.cls is not None}
    assert ROUTE_POLICY and set(ROUTE_POLICY) <= live, "Stale per-route policy key"
    assert {(cls, method) for cls, method, _name in ROUTE_POLICY}.isdisjoint(REVIEWED_POLICY), \
        "A route row and a class row for one verb: the class row would be shadowed"


def test_one_view_class_can_carry_different_contracts_per_url_name():
    from tests.census.adapters.d07_authority import policy_for
    from tests.census.inventory_census_D07 import operations
    wanted = {"analytics-active-loans": {"view_audit"}, "analytics-booking-utilization": {"manage_bookings"}}
    found = {op.bare_name: op for op in operations() if op.bare_name in wanted and op.method == "GET"}
    assert set(found) == set(wanted)
    assert found["analytics-active-loans"].cls is found["analytics-booking-utilization"].cls  # one class, two contracts
    for name, op in found.items():
        assert policy_for(op) == frozenset({("any", frozenset(wanted[name]))})


def test_analytics_rows_equal_the_registry_actions():
    """Each `analytics-<key>` route row names exactly the registry's `definition_actions` of the key its URL binds."""
    import re
    from django.urls import resolve
    from apps.operations.report_registry import REPORT_REGISTRY
    from apps.operations.report_types import definition_actions
    from tests.census.adapters.d07_authority import policy_for
    from tests.census.inventory_census_D07 import PARAM, operations
    from tests.census.role_contracts_r13_02_census_D07 import ANALYTICS_KEYS, INVENTORY_ANALYTICS
    seen = set()
    for op in operations():
        if op.method != "GET" or not op.bare_name.startswith("analytics-") or op.bare_name == "analytics-generic":
            continue
        bound = resolve(PARAM.sub("1", op.path)).kwargs.get("report_key")
        if bound not in ANALYTICS_KEYS:
            continue  # an analytics route another lane classifies (platform / aggregate)
        seen.add(bound)
        assert op.bare_name == "analytics-" + bound, op.bare_name
        definition = REPORT_REGISTRY[bound]
        assert definition.previewable and not definition.subject_kind and not definition.platform_only
        assert set(ANALYTICS_KEYS[bound]) == set(definition_actions(definition)), bound
        # 1290 sweep: require the registry action plus the handler's existing desk-only exclusion; backend/apps/operations/views_report_helpers.py:63-73,133-136
        actions = frozenset(definition_actions(definition))
        wanted = (("any_except", actions | {"refuse_handout_only"}) if bound in INVENTORY_ANALYTICS else ("any", actions))
        assert policy_for(op) == frozenset({wanted})
    assert seen == set(ANALYTICS_KEYS), "An analytics key row has no live route"


def test_makerspace_page_editor_rows_cover_every_makerspace_mount_and_none_of_the_organization_mount():
    from tests.census.inventory_census_D07 import operations
    from tests.census.role_contracts_r13_census_D07 import ROUTE_POLICY
    names = {name for _cls, _method, name in ROUTE_POLICY}
    mounted = {op.bare_name for op in operations() if op.bare_name.startswith("makerspace-public-page-")}
    assert mounted and mounted <= names
    assert not any(name.startswith("organization-public-page-") for name in names)


def test_non_role_routes_are_live_staff_class_routes_with_a_written_reason():
    from tests.census.adapters.d07_non_role import ANONYMOUS_OPEN, NON_ROLE_ROUTES, OWN_ACCOUNT, PLATFORM_GATE, PUBLIC, STATION, TOKEN
    from tests.census.inventory_census_D07 import operations, staff
    live = {op.bare_name for op in operations() if staff(op)}
    assert set(NON_ROLE_ROUTES) <= live, "A non-role route left the staff class: delete its row"
    assert {kind for kind, _reason in NON_ROLE_ROUTES.values()} <= {PUBLIC, TOKEN, OWN_ACCOUNT, STATION, PLATFORM_GATE}
    assert all(reason.strip() and "\n" not in reason for _kind, reason in NON_ROLE_ROUTES.values())
    assert ANONYMOUS_OPEN == {PUBLIC, TOKEN}


def test_non_role_and_organization_operations_leave_the_role_matrix_but_stay_staff_class():
    from tests.census.adapters.d07_non_role import is_non_role
    from tests.census.adapters.d07_org_kind import is_org_derived
    from tests.census.inventory_census_D07 import operations, role_subject, staff
    left = [op for op in operations() if staff(op) and not role_subject(op)]
    from tests.census.adapters.d07_org_page_kind import is_org_page  # round 14 lane E: the 12 page-editor mounts run in their own matrix
    assert left and all(is_non_role(op) or is_org_derived(op) or is_org_page(op) for op in left)
    assert not [op for op in left if is_non_role(op) and is_org_derived(op)], "One reviewed home per operation"
    from apps.accounts.delegated_routes import route_class  # the product registry is untouched
    assert all(route_class(op.bare_name) is not None for op in left)
