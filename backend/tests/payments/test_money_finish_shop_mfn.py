"""MONEY-FINISH (decision 1233; contract 733/1204): the shop's staff routes and the member's own checkout answer by standing.

Shop: signed out 401, staff WITH standing but without the action 403, a plain member (no staff standing) a 404 byte-identical
to a missing space, and the home manager is never answered 404 (rule 1215). Member checkout: the owner of a charge with a live
hosted page gets 200; another member of the space and a member of ANOTHER space get what a missing charge gets."""
import pytest
from rest_framework.test import APIClient

from tests.accounts.account_factories import make_staff
from tests.events.checkin_helpers import make_event
from tests.l5_local.helpers import client, dues, setup
from tests.modules.switch_matrix_helpers import CORE, LIVE_FEATURES, MODULE_KEYS
from tests.payments.account_helpers import make_payer
from tests.payments.mfn_cells import NOBODY, same as _same
from tests.return_helpers import make_space
from apps.payments.models import Payment

pytestmark = pytest.mark.django_db
LIVE_URL = "https://checkout.example.test/session/mfn"


def _shop_world(slug):
    space = make_space(slug)
    space.enabled_modules = sorted(set(MODULE_KEYS) | CORE)
    space.enabled_features = sorted(LIVE_FEATURES)
    space.save(update_fields=["enabled_modules", "enabled_features"])
    return space, make_staff(space, username=f"{slug}-mgr", password="x"), make_payer(f"{slug}-member", space), \
        make_staff(space, username=f"{slug}-inv", role_slug="inventory_manager", password="x")


def _routes(space):
    event = make_event(space, "Shop day")
    base = f"/api/v1/admin/makerspaces/{space.pk}/shop"
    return {
        "admin-shop-settings": ("get", f"{base}/settings/", None, 200),
        "admin-shop-products": ("get", f"{base}/products/", None, 200),
        "admin-shop-event-offer": ("put", f"{base}/event-offers/{event.pk}/", {"variant_ids": []}, 200),
        "admin-shop-pos-quote": ("post", f"{base}/pos/quote/", {}, 400),
        "admin-shop-pos-sale": ("post", f"{base}/pos/sale/", {}, 400),
        "admin-shop-cash-sessions": ("get", f"{base}/cash-sessions/", None, 200),
    }


def _call(user, method, url, body):
    api = client(user) if user is not None else APIClient()
    return getattr(api, method)(url, body, format="json") if body is not None else getattr(api, method)(url)


@pytest.mark.parametrize("name", [
    "admin-shop-settings", "admin-shop-products", "admin-shop-event-offer", "admin-shop-pos-quote",
    "admin-shop-pos-sale", "admin-shop-cash-sessions"])
def test_shop_staff_route_answers_by_standing(name):
    space, manager, member, desk = _shop_world("mfn-shop")
    method, url, body, ok = _routes(space)[name]
    ghost = url.replace(f"/makerspaces/{space.pk}/", f"/makerspaces/{NOBODY}/")
    assert _call(None, method, url, body).status_code == 401
    refused = _call(desk, method, url, body)
    assert (refused.status_code, refused.json()["code"]) == (403, "permission_denied")
    real, none = _call(member, method, url, body), _call(member, method, ghost, body)
    assert none.status_code == 404
    _same(real, none)
    assert _call(manager, method, url, body).status_code == ok  # home control: never a 404


def test_member_payment_checkout_hides_foreign_and_other_owners_charges_exactly_like_a_missing_one():
    space, _manager, owner = setup("mfn-pay")
    other_space, _other_manager, stranger = setup("mfn-pay-b")
    bystander = make_payer("mfn-pay-bystander", space)
    payment = dues(space, owner)
    Payment.objects.filter(pk=payment.pk).update(checkout_url=LIVE_URL, external_order_id=f"order-{payment.pk}")
    url = lambda pk: f"/api/v1/member/makerspaces/{space.pk}/payments/{pk}/checkout"  # noqa: E731
    before = Payment.objects.filter(pk=payment.pk).values().get()
    assert _call(None, "post", url(payment.pk), None).status_code == 401
    missing = _call(bystander, "post", url(NOBODY), None)
    assert (missing.status_code, missing.json()["code"]) == (404, "not_found")
    for caller in (bystander, stranger):
        _same(_call(caller, "post", url(payment.pk), None), missing)
    foreign = Payment.objects.get(pk=dues(other_space, make_payer("mfn-pay-b-owner", other_space)).pk)
    _same(_call(bystander, "post", url(foreign.pk), None), missing)
    assert Payment.objects.filter(pk=payment.pk).values().get() == before
    home = _call(owner, "post", url(payment.pk), None)  # the home control, last
    assert (home.status_code, home.json()["checkout_url"]) == (200, LIVE_URL)
