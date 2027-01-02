"""unit-scope-4 L1: only an organization grant of the asked action lifts a unit limit on a whole-space setting."""
import ast
import inspect
from pathlib import Path
from types import SimpleNamespace

import pytest
from django.urls import reverse
from rest_framework.exceptions import PermissionDenied

import apps as apps_package
from apps.accounts import rbac, rbac_organizations
from apps.makerspaces import member_unit_scope as scope
from apps.makerspaces.models import MembershipPlan
from tests.fixed_roles.helpers import staff_account
from tests.makerspaces.l4_helpers import features_on
from tests.return_helpers import authenticated_client, make_space
from tests.unit_scope_helpers import confine, refused, units

Action = rbac.Action
ACTOR = SimpleNamespace(is_authenticated=True, pk=5)


# --- no database -------------------------------------------------------------------------------------

@pytest.fixture
def grants(monkeypatch):
    """ACTOR is limited to unit IN; the set holds what an organization grants them in the space."""
    held = set()
    row = SimpleNamespace(unit=SimpleNamespace(path="/IN/"))
    rows = SimpleNamespace(filter=lambda **_k: SimpleNamespace(select_related=lambda *_a: [row]))
    spaces = SimpleNamespace(filter=lambda **_k: SimpleNamespace(first=lambda: object()))
    monkeypatch.setattr(scope, "StaffUnitScope", SimpleNamespace(objects=rows))
    monkeypatch.setattr(scope, "Makerspace", SimpleNamespace(objects=spaces))
    monkeypatch.setattr(scope, "membership_feature_on", lambda *_a: True)
    monkeypatch.setattr(scope, "is_platform_superadmin", lambda _user: False)
    monkeypatch.setattr(scope, "_grouping_rules", lambda *_a: None)
    monkeypatch.setattr(rbac_organizations, "_org_actions_for", lambda *_a, **_k: set(held))
    monkeypatch.setattr(scope.rbac, "can", lambda _user, action, _space: action in held)
    return held


def test_an_unrelated_organization_grant_does_not_lift_the_limit(grants):
    grants.add(Action.VIEW_INVENTORY)
    with pytest.raises(PermissionDenied):
        scope.require_space_wide(ACTOR, 7, Action.MANAGE_MAKERSPACE)
    with pytest.raises(PermissionDenied):  # holding none of the actions is no way round either
        scope.require_space_wide_any(ACTOR, 7, (Action.MANAGE_MAKERSPACE, Action.MANAGE_MEMBERS))
    grants.add(Action.MANAGE_MAKERSPACE)
    scope.require_space_wide(ACTOR, 7, Action.MANAGE_MAKERSPACE)


def _calls():
    root = Path(apps_package.__path__[0])
    for path in root.rglob("*.py"):
        source = path.read_text(encoding="utf-8")
        if "require_space_wide" not in source:
            continue
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.Call) and "require_space_wide" == getattr(
                    node.func, "id", getattr(node.func, "attr", "")):
                yield f"{path.relative_to(root).as_posix()}:{node.lineno}", node


def test_every_call_names_its_action():
    """The runtime would only fail when the route is used; this fails as soon as the call is written."""
    assert inspect.signature(scope.require_space_wide).parameters["action"].default is inspect.Parameter.empty
    calls = dict(_calls())
    assert len(calls) > 10
    unnamed = []
    for place, node in calls.items():
        action = node.args[2] if len(node.args) > 2 else next(
            (word.value for word in node.keywords if word.arg == "action"), None)
        if action is None or (isinstance(action, ast.Constant) and action.value is None):
            unnamed.append(place)
    assert not unnamed, f"Name the action the surface asks for: {unnamed}"


# --- PostgreSQL ----------------------------------------------------------------------------------------

@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("route,method,right", [
    ("admin-membership-plans", "post", Action.MANAGE_MAKERSPACE),
    ("admin-membership-plan-detail", "patch", Action.MANAGE_MAKERSPACE),
    ("admin-membership-admission", "patch", Action.MANAGE_MAKERSPACE),
    ("admin-plan-units", "put", Action.MANAGE_MEMBER_UNITS),
])
def test_the_routes_refuse_an_unrelated_grant_and_accept_the_right_one(route, method, right, monkeypatch):
    space = make_space("us4-l1")
    space.enabled_modules = sorted({*(space.enabled_modules or []), "membership", "member_accounts"})
    space.save(update_fields=["enabled_modules"])
    features_on(space, "public_plans")
    lead = staff_account(space, "l1-lead")
    confine(space, lead, units(space)[0])
    plan = MembershipPlan.objects.create(makerspace=space, name="Basic", slug="basic", interval="monthly")
    kwargs = {"admin-membership-plan-detail": {"pk": plan.pk},
              "admin-plan-units": {"makerspace_id": space.pk, "plan_id": plan.pk}}.get(route, {"makerspace_id": space.pk})
    body = {"admin-plan-units": {"unit_ids": []}, "admin-membership-plans": {
        "name": "Second", "slug": "second", "interval": "monthly", "amount": "0.000", "currency": "usd"}}.get(route, {})
    granted = {Action.VIEW_INVENTORY}
    monkeypatch.setattr(rbac_organizations, "_org_actions_for", lambda *_a, **_k: set(granted))
    call = getattr(authenticated_client(lead), method)
    assert refused(call(reverse(route, kwargs=kwargs), body, format="json"))
    granted.add(right)
    answer = call(reverse(route, kwargs=kwargs), body, format="json")
    assert not refused(answer) and answer.status_code in (200, 201), answer.content
