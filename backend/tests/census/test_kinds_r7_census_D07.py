"""Decision 724: the round-7 verdict kinds (standing_only, settings_authority, subject_dependent, self) - engine guards."""
import pytest

pytestmark = [pytest.mark.area_auth, pytest.mark.area_tenancy]


def _held(slug):
    from tests.fixed_roles.test_role_access_matrix import IMPLIED_FOR, STORED
    return frozenset(STORED[slug] | IMPLIED_FOR.get(slug, set()))


def _c(kind, *actions):
    return frozenset({(kind, tuple(actions))})


def test_standing_only_admits_every_role_with_standing_and_refuses_the_account_without_any():
    from tests.census.adapters.d07_authority import ADMITTED, REFUSED, verdict
    row = _c("standing_only")
    assert verdict(row, "member", frozenset()) == REFUSED
    for slug in ("space_manager", "inventory_manager", "machine_manager"):
        assert verdict(row, slug, _held(slug)) == ADMITTED


def test_standing_only_needs_a_recorded_standing_check_but_may_shape_with_an_action_question():
    from tests.census.adapters.d07_authority import STANDING, gates, verify_policy
    row = tuple(_c("standing_only"))
    verify_policy(row, [(STANDING, frozenset(), True)])
    with pytest.raises(AssertionError, match="omitted reviewed authority checks"):
        verify_policy(row, [])  # the handler never checked standing: the row is unproven
    verify_policy(row, [(STANDING, frozenset(), True), ("all", frozenset({"manage_events"}), True)])  # shaping only
    assert ("standing", frozenset()) in gates([(STANDING, frozenset(), True)])


def test_settings_authority_mirrors_decide_for_a_world_without_grants_or_locks():
    from tests.census.adapters.d07_authority import ADMITTED, REFUSED, verdict
    rental = _c("settings_authority", "inventory", "default_loan_days")
    assert verdict(rental, "space_manager", _held("space_manager")) == ADMITTED
    assert verdict(rental, "inventory_manager", _held("inventory_manager")) == ADMITTED  # fixed exception C-11d
    assert verdict(rental, "event_manager", _held("event_manager")) == "not_delegated"  # standing, no delegation
    assert verdict(rental, "member", frozenset()) == REFUSED
    other = _c("settings_authority", "inventory", "loan_max_active")  # not a fixed exception: needs a grant
    assert verdict(other, "inventory_manager", _held("inventory_manager")) == "not_delegated"
    finance = _c("settings_authority", "payments", "payments.stripe")
    assert verdict(finance, "inventory_manager", _held("inventory_manager")) == "not_delegated"
    assert verdict(finance, "space_manager", _held("space_manager")) == ADMITTED


def test_settings_authority_requires_the_handler_to_reach_decide_for_that_module():
    from tests.census.adapters.d07_authority import verify_policy
    row = tuple(_c("settings_authority", "shop", "shop.online"))
    verify_policy(row, [("settings", frozenset({"shop", "shop.online"}), True)])
    verify_policy(tuple(_c("settings_authority", "*", "shop.online")), [("settings", frozenset({"events", "shop.online"}), True)])
    for log in ([], [("settings", frozenset({"shop", "shop.online"}), False)],
                [("settings", frozenset({"events", "shop.online"}), True)]):
        with pytest.raises(AssertionError, match="omitted reviewed authority checks"):
            verify_policy(row, log)


def test_subject_dependent_only_resolves_the_relation_the_census_can_set():
    from tests.census.adapters.d07_authority import ADMITTED, REFUSED, verdict
    from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter
    staff = _c("subject_dependent", "staff", "view_finance")
    assert verdict(staff, "space_manager", _held("space_manager")) == ADMITTED
    assert verdict(staff, "event_manager", frozenset({"manage_events"})) == REFUSED
    for relation in ("owner", "org_member", "other"):
        with pytest.raises(UnsupportedAdapter, match="D07_SUBJECT_RELATION_NOT_SETTABLE"):
            verdict(_c("subject_dependent", relation, "view_finance"), "space_manager", _held("space_manager"))


def test_subject_dependent_requires_the_recorded_action_check():
    from tests.census.adapters.d07_authority import verify_policy
    row = tuple(_c("subject_dependent", "staff", "view_finance"))
    verify_policy(row, [("all", frozenset({"view_finance"}), True)])
    with pytest.raises(AssertionError, match="omitted reviewed authority checks"):
        verify_policy(row, [])


def test_self_admits_every_role_including_the_one_with_no_staff_action_and_forbids_action_gates():
    from tests.census.adapters.d07_authority import ADMITTED, verdict, verify_policy
    row = _c("self")
    assert verdict(row, "member", frozenset()) == ADMITTED
    verify_policy(tuple(row), [])
    with pytest.raises(AssertionError, match="asked an action question"):
        verify_policy(tuple(row), [("all", frozenset({"manage_members"}), True)])


def test_a_mixed_row_takes_the_stricter_half():
    from tests.census.adapters.d07_authority import ADMITTED, REFUSED, verdict
    mixed = _c("standing_only") | {("all", frozenset({"manage_events"}))}
    assert verdict(mixed, "event_manager", _held("event_manager")) == ADMITTED
    assert verdict(mixed, "inventory_manager", _held("inventory_manager")) == REFUSED


def test_every_merged_round7_row_uses_a_known_kind():
    from tests.census.adapters.d07_kinds_r13 import R13_KINDS  # 1290 sweep: merged R13 rows include action exclusions; backend/apps/notifications/views.py:61
    from tests.census.adapters.d07_kinds_r14a import R14A_KINDS  # 1290 sweep: merged R14A rows include area-scoped objects; backend/apps/payments/views_pricing_items.py:77
    from tests.census.adapters.d07_kinds_r14b import R14B_KINDS  # 1290 sweep: R14B handles source-action gates before booking reach; backend/apps/bookings/loan_context_services.py:74
    from tests.census.adapters.d07_kinds_r14c import R14C_KINDS  # 1290 sweep: merged R14C rows include delegated machine access; backend/apps/admin_api/views_recipient_rules.py:50
    from tests.census.adapters.d07_kinds_r14d import R14D_KINDS  # 1290 sweep: merged R14D rows include reviewer ownership; backend/apps/events/hackathons/views_stage_reviews.py:31
    from tests.census.adapters.d07_kinds_r14e import R14E_KINDS  # 1290 sweep: merged R14E rows include requester-only jobs; backend/apps/card_designs/jobs.py:143
    from tests.census.adapters.d07_kinds_r7 import R7_KINDS
    from tests.census.role_contracts_r5_census_D07 import POLICY
    known = {"all", "any", "filter", "identity", "grant", "machine", "decided_404", "standing"} | R7_KINDS
    known |= R13_KINDS | R14A_KINDS | R14B_KINDS | R14C_KINDS | R14D_KINDS | R14E_KINDS  # 1290 sweep: POLICY merges later contracts, including requester-only card jobs; backend/apps/card_designs/jobs.py:143
    assert {kind for clauses in POLICY.values() for kind, _a in clauses} <= known
