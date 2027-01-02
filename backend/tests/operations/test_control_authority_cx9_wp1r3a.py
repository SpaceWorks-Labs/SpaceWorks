"""The real ModelAdmin registry x every fixed role for these four areas."""
from itertools import combinations

import pytest
from django.contrib import admin
from django.test import RequestFactory

from apps.accounts import rbac
from apps.boxes.models import Box
from apps.inventory.models import InventoryAsset, InventoryProduct
from apps.makerspaces.role_catalog import ROLE_CATALOG
from apps.operations.models import StocktakeSession
from tests.fixed_roles.helpers import staff_account
from tests.modules.switch_matrix_object_helpers import object_world
from tests.r2_superadmin_local.helpers import superadmin

pytestmark = [pytest.mark.django_db, pytest.mark.area_inventory, pytest.mark.area_asset_units,
              pytest.mark.area_containers, pytest.mark.area_stocktake]


def test_control_models_require_platform_authority_for_every_fixed_role():
    space, _, _ = object_world(False)
    models = {InventoryProduct, InventoryAsset, Box, StocktakeSession}
    registered = {model: model_admin for model, model_admin in admin.site._registry.items() if model in models}
    assert set(registered) == models
    request = RequestFactory().get("/control/")
    for role in ROLE_CATALOG:
        request.user = staff_account(space, "r3a-control-" + role.slug, role.slug)
        for model_admin in registered.values():
            assert model_admin.has_view_permission(request) is False
            assert model_admin.has_add_permission(request) is False
            assert model_admin.has_change_permission(request) is False
            assert model_admin.has_delete_permission(request) is False
    request.user = superadmin("r3a-control-platform")
    for model_admin in registered.values():
        assert model_admin.has_view_permission(request) is True


def test_all_valid_role_combinations_keep_inventory_scope_and_action_union():
    space, _, objects = object_world(False)
    from tests.return_helpers import make_space
    other = make_space("r3a-role-combo-foreign")
    foreign = StocktakeSession.objects.create(makerspace=other)
    combinable = tuple(role.slug for role in ROLE_CATALOG if role.combinable)
    assert {role.slug for role in ROLE_CATALOG if not role.combinable} == {"space_manager", "member"}
    for count in range(2, len(combinable) + 1):
        for index, slugs in enumerate(combinations(combinable, count)):
            actor = staff_account(space, "r3a-combo-{count}-{index}".format(count=count, index=index), *slugs)
            expected = {rbac.Action.VIEW_INVENTORY: bool({"inventory_manager", "handover"} & set(slugs)),
                        rbac.Action.EDIT_INVENTORY: "inventory_manager" in slugs,
                        rbac.Action.MANAGE_QR: "inventory_manager" in slugs,
                        rbac.Action.MANAGE_MAKERSPACE: False}
            for action, allowed in expected.items():
                assert rbac.can(actor, action, space.pk) is allowed, (slugs, action)
                rows = rbac.scope_by_action(actor, action, StocktakeSession.objects.all())
                assert rows.filter(pk=objects["stocktake"].pk).exists() is allowed
                assert rows.filter(pk=foreign.pk).exists() is False
