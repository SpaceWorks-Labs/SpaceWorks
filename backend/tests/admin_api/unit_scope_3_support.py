"""Shared by the unit-scope-3 tests (decision 2242): a patched gate for the database-free cases, a real space for the rest.

`limits` patches the one question every gate asks ("is this actor confined to a unit for this action?"), so a test
proves the gate asks it, and that whole-space staff still pass.
"""
from types import SimpleNamespace as NS

import pytest
from rest_framework.exceptions import PermissionDenied

from apps.accounts import rbac
from apps.makerspaces import member_unit_scope as scope
from apps.makerspaces.models import Makerspace
from apps.makerspaces.models_member_units import StaffUnitScope
from tests.admin_api.test_member_scope_b15 import World
from tests.return_helpers import authenticated_client

A = rbac.Action
SPACE = Makerspace(pk=7)
ACTOR = NS(pk=3, is_authenticated=True, is_active=True, access_status="active", retired_at=None,
           must_change_password=False)
EVERY_ACTION = frozenset(value for name, value in vars(A).items() if name.isupper())

#: The switches the money screens need.
MONEY = ("charges.enabled", "charges.pricing", "charges.discounts", "charges.loans", "loans.enabled",
         "loans.fee_waivers")


@pytest.fixture
def limits(monkeypatch):
    """`held` = the actions the actor has; `narrow` = those that reach one unit only."""
    state = NS(held=set(EVERY_ACTION), narrow=set())
    monkeypatch.setattr(rbac, "can", lambda actor, action, makerspace_id=None: action in state.held)
    monkeypatch.setattr(scope, "_is_narrowed", lambda actor, space_id, action=None: action in state.narrow)
    return state


def refused(call, *args, **kwargs):
    with pytest.raises(PermissionDenied) as caught:
        call(*args, **kwargs)
    return caught.value.detail["code"] == "unit_scope_forbids"


def forbids(response):
    return response.status_code == 403 and response.json()["code"] == "unit_scope_forbids"


def three(slug, *features, modules=()):
    """(world, limited lead, whole-space boss, a function that removes the lead's limit)."""
    world = World(slug)
    space = world.space
    space.enabled_modules = sorted(set(space.enabled_modules) | set(modules))
    space.enabled_features = sorted(set(space.enabled_features) | set(features))
    space.save(update_fields=["enabled_modules", "enabled_features"])
    unlimit = StaffUnitScope.objects.filter(makerspace=space).delete
    return world, authenticated_client(world.lead), authenticated_client(world.boss), unlimit
