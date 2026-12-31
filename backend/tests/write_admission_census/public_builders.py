"""Public shop commands with an item that is on sale, seeded as the shop route tests seed it."""

from django.urls import reverse


def shop_request(key, _settings, _monkeypatch):
    from tests.shop.helpers import line
    from tests.shop.route_fixtures_cx11b_g5 import seed

    name, _ = key
    s = seed(False)
    path = reverse(name, kwargs={"makerspace_slug": s.space.slug})
    return path, {"lines": [line(s.variant)]}, s.space, s.buyer, 201 if name == "public-shop-orders" else 200


PUBLIC_BUILDERS = {("public-shop-orders", "POST"): shop_request, ("public-shop-quote", "POST"): shop_request}
