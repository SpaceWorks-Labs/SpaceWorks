"""Backend R1 finding 7: safe standing, then switches, then action authority."""
import pytest
from django.core.cache import cache
from django.urls import reverse

from tests.fixed_roles.helpers import staff_account
from tests.modules.switch_matrix_object_helpers import client_for
from tests.payments.route_support_cx11b_g5 import no_domain_writes
from tests.shop.route_fixtures_cx11b_g5 import seed
from tests.shop.test_cross_audit_order_conditions_cx9_wp5 import snapshot

pytestmark = [pytest.mark.django_db, pytest.mark.area_shop]


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("role", ["technician", "inventory_manager", "handover"])
@pytest.mark.parametrize("route,method", [("admin-shop-products", "get"), ("admin-shop-products", "post"),
                                        ("admin-shop-pos-quote", "post"), ("admin-shop-pos-sale", "post")])
def test_disabled_shop_precedes_missing_action_but_enabled_shop_keeps_the_403(native, role, route, method):
    world = seed(False)
    local = staff_account(world.space, "r1-local-" + role, role)
    caller = client_for(local, world.space, native)
    target = reverse(route, kwargs={"makerspace_id": world.space.pk})
    modules = list(world.space.enabled_modules)
    before = snapshot()
    for disabled in (True, False, True, False):
        world.space.enabled_modules = [key for key in modules if key != "shop"] if disabled else modules
        world.space.save(update_fields=["enabled_modules"])
        cache.clear()
        with no_domain_writes():
            response = getattr(caller, method)(target, {}, format="json")
        assert (response.status_code, response.json()["code"]) == (
            (404, "module_disabled") if disabled else (403, "permission_denied"))
        assert snapshot() == before
        with no_domain_writes():
            foreign = getattr(world.foreign, method)(target, {}, format="json")
        assert (foreign.status_code, foreign.json()["code"]) == (404, "not_found")
        assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
def test_feature_off_retains_its_typed_404_and_restore_keeps_the_rows(native):
    world = seed(native)
    target = reverse("admin-shop-cash-sessions", kwargs={"makerspace_id": world.space.pk})
    features = list(world.space.enabled_features)
    before = snapshot()
    for enabled in (True, False, True):
        world.space.enabled_features = features if enabled else [key for key in features if key != "shop.cash_up"]
        world.space.save(update_fields=["enabled_features"])
        cache.clear()
        with no_domain_writes():
            response = world.client.get(target)
        assert (response.status_code, response.json().get("code")) == (
            (200, None) if enabled else (404, "feature_disabled"))
        assert snapshot() == before


@pytest.mark.parametrize("state", ["suspended", "archived"])
def test_unservable_local_space_is_concealed_before_any_shop_switch_disclosure(state):
    from django.utils import timezone
    from rest_framework.exceptions import NotFound
    from apps.shop.gates import staff_space
    world = seed(False)
    actor = staff_account(world.space, "r1-unservable", "technician")
    changes = {"lifecycle_state": "suspended"} if state == "suspended" else {"archived_at": timezone.now()}
    changes["enabled_modules"] = [key for key in world.space.enabled_modules if key != "shop"]
    type(world.space).objects.filter(pk=world.space.pk).update(**changes)
    before = snapshot()
    with no_domain_writes(), pytest.raises(NotFound) as caught:
        staff_space(actor, world.space.pk)
    assert (caught.value.status_code, caught.value.get_codes()) == (404, "not_found")
    assert snapshot() == before
