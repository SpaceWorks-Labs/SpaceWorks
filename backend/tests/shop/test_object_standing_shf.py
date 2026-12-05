"""SHOP-FINISH (decisions 733/1204/1238/673): shop OBJECT routes answer by standing and the module gate answers first.

Product, variant, order and cash-session routes: signed out 401, STAFF without the action 403 permission_denied, a plain member
(no staff standing) the bare 404 a missing id gets, byte for byte. With the shop module off, home staff get module_disabled
(673) while a foreign or missing id stays the bare 404, so the off switch reveals nothing about objects."""
import pytest
from rest_framework.test import APIClient

from apps.shop.models import ShopCashSession, ShopOrder
from tests.accounts.account_factories import make_staff
from tests.payments.mfn_cells import NOBODY, same
from tests.shop.helpers import client, member, module_off, product, shop_space

pytestmark = pytest.mark.django_db


def _world(slug):
    space = shop_space(slug, "shop.cash_up")
    boss = make_staff(space, username=f"{slug}-mgr", password="x")
    desk = make_staff(space, username=f"{slug}-inv", role_slug="inventory_manager", password="x")
    row, variant = product(space, boss, stock=5)
    order = ShopOrder.objects.create(makerspace=space, currency="INR", pickup_code=f"SHF{space.pk}")
    cash = ShopCashSession.objects.create(makerspace=space, currency="inr", opening_float=0, opened_by=boss)
    urls = {
        "product-get": ("get", f"/api/v1/admin/shop/products/{row.pk}/", f"/api/v1/admin/shop/products/{NOBODY}/"),
        "variant-delete": ("delete", f"/api/v1/admin/shop/variants/{variant.pk}/", f"/api/v1/admin/shop/variants/{NOBODY}/"),
        "order-get": ("get", f"/api/v1/admin/shop/orders/{order.pk}/", f"/api/v1/admin/shop/orders/{NOBODY}/"),
        "order-ready": ("post", f"/api/v1/admin/shop/orders/{order.pk}/ready/", f"/api/v1/admin/shop/orders/{NOBODY}/ready/"),
        "cash-close": ("post", f"/api/v1/admin/shop/cash-sessions/{cash.pk}/close/",
                       f"/api/v1/admin/shop/cash-sessions/{NOBODY}/close/"),
    }
    return space, boss, desk, member(space), urls


def _call(user, method, url):
    api = client(user) if user is not None else APIClient()
    return getattr(api, method)(url, {"counted_cash": "0"} if "/close/" in url else {}, format="json")


@pytest.mark.parametrize("name", ["product-get", "variant-delete", "order-get", "order-ready", "cash-close"])
def test_shop_object_route_answers_by_standing(name):
    space, boss, desk, plain, urls = _world("shf-obj")
    method, url, ghost_url = urls[name]
    assert _call(None, method, url).status_code == 401
    refused = _call(desk, method, url)  # inventory manager: staff standing, no shop action
    assert (refused.status_code, refused.json()["code"]) == (403, "permission_denied")
    missing = _call(plain, method, ghost_url)
    assert (missing.status_code, missing.json()["code"]) == (404, "not_found")
    same(_call(plain, method, url), missing)
    other = shop_space("shf-obj-b", "shop.cash_up")
    outsider = make_staff(other, username="shf-obj-b-mgr", password="x")
    same(_call(outsider, method, url), missing)
    assert _call(boss, method, url).status_code != 404  # home control


def test_module_gate_answers_first_for_home_staff_and_hides_object_existence():
    space, boss, _desk, plain, urls = _world("shf-off")
    other = shop_space("shf-off-b", "shop.cash_up")
    outsider = make_staff(other, username="shf-off-b-mgr", password="x")
    module_off(space)
    for name, (method, url, ghost_url) in urls.items():
        off = _call(boss, method, url)
        assert (off.status_code, off.json()["code"]) == (404, "module_disabled"), name
        missing = _call(outsider, method, ghost_url)
        assert (missing.status_code, missing.json()["code"]) == (404, "not_found"), name
        same(_call(outsider, method, url), missing)
        same(_call(plain, method, url), missing)
