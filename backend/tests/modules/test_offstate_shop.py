"""Shop capabilities leave POS available."""

import pytest
from django.urls import reverse

from apps.shop.models import ShopOrder
from apps.shop.services_cash import open_cash
from tests.modules.family_helpers import family_space
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes, switch
from tests.shop.helpers import client, line, manager, payment_for, product
from tests.shop.helpers import switch as enable

pytestmark = [pytest.mark.django_db, pytest.mark.area_shop]


@pytest.mark.parametrize("feature", ["shop.online", "shop.cash_up"])
def test_switching_off_online_or_cash_sessions_leaves_the_desk_sale_live(feature):
    space = family_space("mm2-shop-features", "shop")
    enable(space, "charges.enabled", "charges.shop", "shop.online", "shop.cash_up")
    seller = manager(space)
    _, variant = product(space, seller, name="Desk item", price="10.00", stock=2)
    session = open_cash(space, actor=seller, opening_float="20.00")
    public_url = reverse("public-shop-products", kwargs={"makerspace_slug": space.slug})
    cash_url = reverse("admin-shop-cash-sessions", kwargs={"makerspace_id": space.pk})
    sale_url = reverse("admin-shop-pos-sale", kwargs={"makerspace_id": space.pk})
    public, staff = client(), client(seller)

    assert public.get(public_url).status_code == 200
    assert staff.get(cash_url).status_code == 200
    original = switch(space, feature)
    with no_domain_writes():
        if feature == "shop.online":
            refused = public.get(public_url)
            cash = staff.get(cash_url)
            assert cash.status_code == 200
            assert [row["id"] for row in cash.data["results"]] == [session.pk]
        else:
            refused = staff.post(cash_url, {"opening_float": "20.00"}, format="json")
            assert public.get(public_url).status_code == 200
    assert (refused.status_code, refused.data["code"], refused.data["feature"]) == (
        404, "feature_disabled", feature,
    )

    sold = staff.post(
        sale_url, {"lines": [line(variant)], "method": "cash", "reference": "MM2-DESK"}, format="json",
    )
    assert sold.status_code == 201, sold.data

    order = ShopOrder.objects.get(pk=sold.data["id"])
    assert order.status == ShopOrder.Status.COLLECTED
    assert order.cash_session_id == (session.pk if feature == "shop.online" else None)
    assert payment_for(order).manual_settlements.get().reference == "MM2-DESK"
    variant.refresh_from_db()
    assert variant.on_hand == 1
    switch(space, feature, original=original)
    assert public.get(public_url).status_code == 200
    cash = staff.get(cash_url)
    assert cash.status_code == 200
    assert [row["id"] for row in cash.data["results"]] == [session.pk]
