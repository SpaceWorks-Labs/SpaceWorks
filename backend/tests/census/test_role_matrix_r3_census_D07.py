"""R3 pins (decision 619): reviewed-contract hygiene, the event-id oracle and family construction scope."""
import pytest

from tests.census.inventory_census_D07 import operations, staff

pytestmark = [pytest.mark.area_auth, pytest.mark.area_tenancy]


def test_r3_contracts_use_real_actions_and_exact_kinds():
    from apps.accounts.rbac_actions import Action
    from tests.census.role_contracts_r3_census_D07 import POLICY, ROWS
    actions = {value for name, value in vars(Action).items() if name.isupper() and isinstance(value, str)}
    assert ROWS and POLICY
    for key, clauses in POLICY.items():
        assert clauses, key
        for kind, required in clauses:
            assert kind in {"all", "filter", "any", "any_except", "refusal_code", "area_object"}, (key, kind)  # `any` (d07_authority.ANY) is a runner kind: the warranty report row; `refusal_code` (lane C) names a typed refusal code
            if kind in {"refusal_code", "area_object"}:  # required holds typed refusal codes ("finance_required", "404:not_found", "when:<action>") or "base:/area:" action refs, not bare actions
                assert required, (key, required)
                continue
            assert required and set(required) <= actions, (key, required)


def test_r3_contracts_are_disjoint_from_the_earlier_reviewed_contracts_and_live():
    from tests.census.adapters.d07_authority import REVIEWED_POLICY
    from tests.census.role_contracts_r3_census_D07 import POLICY
    live = {(op.cls.__module__ + "." + op.cls.__qualname__, op.method) for op in operations() if op.cls is not None}
    assert set(POLICY) <= live, "An R3 contract names a callback/verb that is not mounted"
    assert set(POLICY) <= set(REVIEWED_POLICY)


def _first(predicate):
    return next(op for op in operations() if staff(op) and predicate(op))


def test_event_id_staff_routes_expect_the_uniform_403_and_tenant_routes_keep_the_404():
    from tests.census.oracles_census_D07 import event_id_staff_route, foreign_answer
    event_route = _first(lambda op: op.bare_name == "admin-event-addons" and op.method == "GET")
    assert event_id_staff_route(event_route)
    assert foreign_answer(event_route, "browser") == (403, "permission_denied")   # 506/524/614
    assert foreign_answer(event_route, "native") == (403, "permission_denied")    # 576
    tenant_route = _first(lambda op: op.cls is not None and op.cls.__name__ == "EmailLogListView")
    assert not event_id_staff_route(tenant_route)
    assert foreign_answer(tenant_route, "browser") == (404, "not_found")          # 481/494
    application = _first(lambda op: op.bare_name.startswith("events-programme-admin-application"))
    assert not event_id_staff_route(application)                                  # 591(e)
    assert foreign_answer(application, "browser") == (404, "not_found")


def test_programme_family_construction_only_reaches_the_d02_families():
    from tests.census.adapters.d07_workflow_rows import FAMILIES
    assert FAMILIES == ("apps.events.staged_forms.", "apps.events.submissions.", "apps.events.judging.",
                        "apps.events.contributions.", "apps.events.mentoring.", "apps.events.hackathons.")
