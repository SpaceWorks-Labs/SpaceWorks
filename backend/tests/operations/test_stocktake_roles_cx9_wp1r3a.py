"""Resolver x role census, including policy/schedule and pre-disclosure refusals."""
import pytest
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.operations.models import StocktakePolicy, StocktakeSchedule
from apps.makerspaces.role_catalog import ROLE_CATALOG
from tests.fixed_roles.helpers import staff_account
from tests.hardware_requests.test_cross_audit_roles_cx9_wp1 import role_client
from tests.modules.switch_matrix_object_helpers import object_world, response_pair, rolled_back
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes, switch
from tests.operations.census_support_cx9_wp1r3a import assert_cases, audit_delta, operations
from tests.operations.route_support_cx11b_g4 import outsider, send, snapshot

pytestmark = [pytest.mark.django_db, pytest.mark.area_stocktake, pytest.mark.area_inventory]
LIVE = (*operations("apps.operations.views_stocktake"), *operations("apps.operations.views_stocktake_discipline"))
WORKFLOW = {("stocktakes", "GET"): "list", ("stocktakes", "POST"): "create",
            ("stocktake-detail", "GET"): "detail", ("stocktake-count-lines", "POST"): "count",
            ("stocktake-resolve-scan", "POST"): "resolve", ("stocktake-complete", "POST"): "complete",
            ("stocktake-approve", "POST"): "approve", ("stocktake-apply-adjustments", "POST"): "apply"}
DISCIPLINE = {("stocktake-policy", "GET"), ("stocktake-policy", "PUT"),
              ("stocktake-schedules", "GET"), ("stocktake-schedules", "POST"),
              ("stocktake-schedule-detail", "GET"), ("stocktake-schedule-detail", "PATCH"),
              ("stocktake-schedule-detail", "DELETE")}


def test_every_stocktake_route_has_real_switch_and_workflow_role_proofs():
    assert_cases(LIVE, set(WORKFLOW) | DISCIPLINE)
    from tests.operations import test_stocktake_routes_cx11b_g4 as base
    from tests.operations import test_stocktake_completion_routes_cx11b_g4 as terminal
    from tests.operations import test_cross_audit_stocktake_cx9_wp1 as roles
    assert set(base.DISCIPLINE) == DISCIPLINE
    functions = [base.test_stocktake_workflow_route_effect_and_retention,
                 terminal.test_stocktake_terminal_commands_prove_real_effects]
    covered = set()
    for function in functions:
        marks = {mark.args[0]: mark.args[1] for mark in function.pytestmark if mark.name == "parametrize"}
        assert set(marks["native"]) == {False, True}
        assert set(marks["key"]) == {"stocktake", "loans.enabled"}
        covered.update(marks["name,method"] if "name,method" in marks else ((name, "POST") for name in marks["name"]))
    assert covered == set(WORKFLOW)
    marks = {mark.args[0]: mark.args[1] for mark in roles.test_stocktake_actions_use_exact_read_count_and_independent_approval_roles.pytestmark
             if mark.name == "parametrize"}
    assert set(marks["operation"]) == set(WORKFLOW.values())
    assert set(marks["slug"]) == {role.slug for role in ROLE_CATALOG}


def target(name, space, objects, schedule):
    if name in {"stocktake-policy", "stocktake-schedules"}:
        return reverse(name, args=[space.pk])
    if name == "stocktake-schedule-detail":
        return reverse(name, args=[space.pk, schedule.pk])
    return reverse(name, args=[space.pk if name == "stocktakes" else objects["stocktake"].pk])


def policy_body(name, method):
    if name == "stocktake-policy" and method == "PUT":
        return {"blind_default": False, "variance_threshold": 2}
    if method == "POST":
        return {"name": "Count 工具", "interval_days": 7, "next_due": str(timezone.localdate())}
    return {"name": "Renamed 工具"} if method == "PATCH" else {}


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_every_discipline_method_for_every_registered_role_has_exact_effect_or_refusal(native):
    assert_cases(LIVE, set(WORKFLOW) | DISCIPLINE)
    space, _, objects = object_world(native)
    policy = StocktakePolicy.objects.create(makerspace=space, blind_default=True, variance_threshold=3)
    schedule = StocktakeSchedule.objects.create(makerspace=space, name="Retained", interval_days=30, next_due=timezone.localdate())
    for role in ROLE_CATALOG:
        actor = staff_account(space, "r3a-policy-" + role.slug, role.slug)
        client = role_client(actor, space, native, role.slug == "member")
        for name, method in (op for op in LIVE if op in DISCIPLINE):
            with rolled_back():
                url = target(name, space, objects, schedule)
                body = policy_body(name, method)
                allowed = role.slug == "space_manager" or (role.slug == "inventory_manager" and method == "GET" and name != "stocktake-schedule-detail")
                before, audits = snapshot(), AuditLog.objects.count()
                if not allowed:
                    with no_domain_writes():
                        response = send(client, method, url, body)
                    # 593: space_for resolves standing first, so every local role without the action is 403.
                    # Decision 733: a plain web member has no STAFF standing, so it gets the uniform 404.
                    assert response_pair(response) == ((404, "not_found") if role.slug == "member" and not native else (403, "permission_denied"))
                    assert snapshot() == before
                    continue
                response = send(client, method, url, body)
                assert response_pair(response) == (201 if method == "POST" else 204 if method == "DELETE" else 200, None)
                actions = {"PUT": "stocktake.policy_updated", "POST": "stocktake.schedule_created",
                           "PATCH": "stocktake.schedule_updated", "DELETE": "stocktake.schedule_deleted"}
                assert audit_delta(audits) == ([] if method == "GET" else [actions[method]])
                if name == "stocktake-policy":
                    stored = StocktakePolicy.objects.get(pk=policy.pk)
                    expected = (False, 2) if method == "PUT" else (True, 3)
                    assert (stored.blind_default, stored.variance_threshold) == expected
                    assert response.data == dict(zip(("blind_default", "variance_threshold"), expected))
                elif method == "DELETE":
                    assert StocktakeSchedule.objects.filter(pk=schedule.pk).count() == 0
                elif method == "GET" and name == "stocktake-schedules":
                    assert [item["id"] for item in response.data["results"]] == [schedule.pk]
                else:
                    stored = StocktakeSchedule.objects.get(pk=response.data["id"])
                    assert stored.makerspace_id == space.pk
                    assert stored.name == ("Count 工具" if method == "POST" else "Renamed 工具" if method == "PATCH" else "Retained")
                    assert StocktakeSchedule.objects.filter(makerspace=space).count() == (2 if method == "POST" else 1)
                if method == "GET":
                    assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("principal", ["foreign", "restricted", "suspended"])
def test_all_stocktake_methods_check_standing_before_each_switch_state(native, principal):
    assert_cases(LIVE, set(WORKFLOW) | DISCIPLINE)
    space, _, objects = object_world(native)
    schedule = StocktakeSchedule.objects.create(makerspace=space, name="Retained", interval_days=30, next_due=timezone.localdate())
    if principal == "foreign":
        client = outsider(native)
        expected = (403, "permission_denied") if native else (404, "not_found")
    else:
        actor = staff_account(space, "r3a-stock-status", "space_manager")
        client = role_client(actor, space, native)
        actor.access_status = principal
        actor.save(update_fields=["access_status"])
        expected = (401, "account_" + principal) if native else (403, "permission_denied")
    for key in ("stocktake", "stocktake.discipline", "loans.enabled"):
        for disabled in (False, True):
            with rolled_back():
                if disabled:
                    switch(space, key)
                for name, method in LIVE:
                    before = snapshot()
                    with no_domain_writes():
                        response = send(client, method, target(name, space, objects, schedule), {})
                    assert response_pair(response) == expected, (name, method, key, disabled)
                    assert snapshot() == before
            space.refresh_from_db()
