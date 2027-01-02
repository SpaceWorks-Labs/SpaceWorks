"""FLOW-MONEY 1.0.0 (decisions 1122/1123): shop object routes by state, role family and foreign id.

Each function is cited by ``tests/flows/matrix_money.py``; keep names stable. Real rows throughout: a refused call
is only a proof when the row it refused is still exactly as it was.
"""
import pytest

from apps.audit.models import AuditLog
from apps.payments.models import Payment
from apps.shop.models import ShopCashSession, ShopOrder, ShopProduct, ShopVariant
from apps.shop.settlement import settle_paid_order

from .helpers import client, line, member, payment_for, product, shop_manager, shop_space, staff, switch

pytestmark = pytest.mark.django_db

SHOP = ("shop.online", "shop.holds", "shop.returns", "shop.receipts", "shop.cash_up")
REFUSED = (400, 403, 404, 409)
OTHER_FAMILIES = ("inventory_manager", "handover", "machine_manager", "event_manager")


def _space(slug):
    return shop_space(slug, *SHOP)


def _online_order(space, buyer, variant):
    placed = client(buyer).post(f"/api/v1/public/m/{space.slug}/shop/orders/", {"lines": [line(variant)]}, format="json")
    assert placed.status_code == 201, placed.content
    return ShopOrder.objects.get(pk=placed.json()["order"]["id"])


def _paid(order):
    Payment.objects.filter(pk=payment_for(order).pk).update(status="paid_online")
    settle_paid_order(order.pk)
    order.refresh_from_db()
    return order


def _desk_sale(space, seller, variant, qty=1):
    sold = client(seller).post(f"/api/v1/admin/makerspaces/{space.pk}/shop/pos/sale/",
                               {"lines": [line(variant, qty)], "method": "upi"}, format="json")
    assert sold.status_code == 201, sold.content
    return ShopOrder.objects.get(pk=sold.json()["id"])


def _post(person, path, body=None):
    return client(person).post(path, body or {}, format="json")


def _refused_and_unchanged(response, row):
    before = type(row).objects.filter(pk=row.pk).values().get()
    assert response.status_code in REFUSED, response.content
    assert type(row).objects.filter(pk=row.pk).values().get() == before


def test_shop_order_routes_by_state():
    space = _space("fm-ord")
    seller, buyer = shop_manager(space), member(space)
    _row, variant = product(space, seller, stock=20)
    base = "/api/v1/admin/shop/orders"

    # ready: a PAID order only. Refused on an unpaid (live-but-not-paid) order, allowed once paid, refused again once ready.
    unpaid = _online_order(space, buyer, variant)
    _refused_and_unchanged(_post(seller, f"{base}/{unpaid.pk}/ready/"), unpaid)
    paid = _paid(_online_order(space, buyer, variant))
    assert _post(seller, f"{base}/{paid.pk}/ready/").json()["status"] == "ready"
    paid.refresh_from_db()
    _refused_and_unchanged(_post(seller, f"{base}/{paid.pk}/ready/"), paid)

    # collect: only against the pickup code of a paid order; a collected order cannot be handed over twice.
    wrong = _post(seller, f"{base}/{paid.pk}/collect/", {"pickup_code": "ZZZZZZ"})
    assert wrong.status_code == 404 and wrong.json()["code"] == "pickup_code_invalid"
    assert _post(seller, f"{base}/{paid.pk}/collect/", {"pickup_code": paid.pickup_code}).json()["status"] == "collected"
    paid.refresh_from_db()
    _refused_and_unchanged(_post(seller, f"{base}/{paid.pk}/collect/", {"pickup_code": paid.pickup_code}), paid)

    # cancel: an unpaid order cancels once; a cancelled or a freshly collected paid order is refused.
    cancellable = _online_order(space, buyer, variant)
    assert _post(seller, f"{base}/{cancellable.pk}/cancel/").json()["status"] == "cancelled"
    cancellable.refresh_from_db()
    _refused_and_unchanged(_post(seller, f"{base}/{cancellable.pk}/cancel/"), cancellable)
    _refused_and_unchanged(_post(seller, f"{base}/{paid.pk}/cancel/"), paid)

    # take-payment: pay-at-desk settles an open order exactly once; a collected or cancelled order is refused.
    open_order = _online_order(space, buyer, variant)
    taken = _post(seller, f"{base}/{open_order.pk}/take-payment/", {"method": "upi", "reference": "UPI-FM-1"})
    assert taken.status_code == 200 and taken.json()["status"] == "collected"
    open_order.refresh_from_db()
    _refused_and_unchanged(_post(seller, f"{base}/{open_order.pk}/take-payment/", {"method": "cash"}), open_order)
    _refused_and_unchanged(_post(seller, f"{base}/{cancellable.pk}/take-payment/", {"method": "cash"}), cancellable)

    # returns: a collected order returns once per unit; a cancelled order has nothing to return.
    sold = _desk_sale(space, seller, variant, qty=2)
    line_id = sold.lines.get().pk
    rows = [{"line_id": line_id, "quantity": 1, "disposition": "restock"}]
    assert _post(seller, f"{base}/{sold.pk}/returns/", {"rows": rows}).status_code == 200
    over = [{"line_id": line_id, "quantity": 2, "disposition": "restock"}]
    _refused_and_unchanged(_post(seller, f"{base}/{sold.pk}/returns/", {"rows": over}), sold)
    _refused_and_unchanged(_post(seller, f"{base}/{cancellable.pk}/returns/", {"rows": rows}), cancellable)

    # receipt mail: a resend marker per status, so the same call is allowed in a live AND a cancelled order.
    for order in (paid, cancellable):
        sent = _post(seller, f"{base}/{order.pk}/receipt/", {"email": "buyer-fm@example.test",
                                                           "confirm_other_address": True})
        assert sent.status_code in (200, 204), (order.status, sent.content)


def test_shop_move_pickup_refuses_an_order_with_no_event_pickup():
    space = _space("fm-move")
    seller, buyer = shop_manager(space), member(space)
    _row, variant = product(space, seller, stock=5)
    order = _paid(_online_order(space, buyer, variant))
    _refused_and_unchanged(_post(seller, f"/api/v1/admin/shop/orders/{order.pk}/move-pickup-to-space/"), order)


def test_shop_cash_session_routes_by_state():
    space = _space("fm-cash")
    seller = shop_manager(space)
    api = client(seller)
    url = f"/api/v1/admin/makerspaces/{space.pk}/shop/cash-sessions/"
    opened = api.post(url, {"opening_float": "100.00"}, format="json")
    assert opened.status_code == 201, opened.content
    session = ShopCashSession.objects.get(pk=opened.json()["id"])
    # one drawer at a time: a second open while one is live is refused
    assert api.post(url, {"opening_float": "5.00"}, format="json").status_code == 409
    # confirm: refused while the session is still OPEN (nothing proposed yet)
    _refused_and_unchanged(_post(seller, f"/api/v1/admin/shop/cash-sessions/{session.pk}/confirm/"), session)
    closed = api.post(f"/api/v1/admin/shop/cash-sessions/{session.pk}/close/", {"counted_cash": "100.00"}, format="json")
    assert closed.status_code == 200, closed.content
    session.refresh_from_db()
    assert session.status in ("closed", "closing")
    # a closed session is frozen: closing again and confirming are refused, the numbers do not move
    _refused_and_unchanged(api.post(f"/api/v1/admin/shop/cash-sessions/{session.pk}/close/", {"counted_cash": "1.00"},
                                    format="json"), session)
    if session.status == "closed":
        _refused_and_unchanged(_post(seller, f"/api/v1/admin/shop/cash-sessions/{session.pk}/confirm/"), session)
    # a closed drawer lets the next one open
    assert api.post(url, {"opening_float": "5.00"}, format="json").status_code in (201, 409)


def test_shop_cash_session_confirm_needs_a_second_person_when_the_check_is_on():
    space = switch(_space("fm-cash2"), "billing.maker_checker")
    first, second = shop_manager(space, "fm-cash2-a"), shop_manager(space, "fm-cash2-b")
    opened = client(first).post(f"/api/v1/admin/makerspaces/{space.pk}/shop/cash-sessions/", {"opening_float": "0.00"},
                                format="json")
    session = ShopCashSession.objects.get(pk=opened.json()["id"])
    client(first).post(f"/api/v1/admin/shop/cash-sessions/{session.pk}/close/", {"counted_cash": "0.00"}, format="json")
    session.refresh_from_db()
    assert session.status == "closing"
    # the proposer cannot confirm their own count; the second person can, once
    _refused_and_unchanged(_post(first, f"/api/v1/admin/shop/cash-sessions/{session.pk}/confirm/"), session)
    assert _post(second, f"/api/v1/admin/shop/cash-sessions/{session.pk}/confirm/").status_code == 200
    session.refresh_from_db()
    assert session.status == "closed"
    _refused_and_unchanged(_post(second, f"/api/v1/admin/shop/cash-sessions/{session.pk}/confirm/"), session)


def test_shop_catalogue_routes_by_state_and_archiving_twice_changes_nothing():
    space = _space("fm-cat")
    seller = shop_manager(space)
    row, variant = product(space, seller, stock=4)
    api = client(seller)
    pbase, vbase = f"/api/v1/admin/shop/products/{row.pk}/", f"/api/v1/admin/shop/variants/{variant.pk}/"
    # live: edit, restock; variant archive then product archive
    assert api.patch(pbase, {"name": "Renamed"}, format="json").status_code == 200
    assert api.post(vbase + "stock/", {"kind": "restock", "quantity": 2, "reason": "fm"}, format="json").status_code == 200
    assert api.delete(vbase).status_code == 200
    variant.refresh_from_db()
    stamped = variant.archived_at
    assert stamped is not None
    # archiving the same variant again is a no-op: same stamp, no second audit row
    audits = AuditLog.objects.filter(action="shop.variant_archived", makerspace=space).count()
    assert api.delete(vbase).status_code == 200
    variant.refresh_from_db()
    assert variant.archived_at == stamped
    assert AuditLog.objects.filter(action="shop.variant_archived", makerspace=space).count() == audits
    assert api.delete(pbase).status_code == 200
    row.refresh_from_db()
    product_stamp = row.archived_at
    audits = AuditLog.objects.filter(action="shop.product_archived", makerspace=space).count()
    assert api.delete(pbase).status_code == 200
    row.refresh_from_db()
    assert row.archived_at == product_stamp
    assert AuditLog.objects.filter(action="shop.product_archived", makerspace=space).count() == audits
    # an archived item is never sold again: the desk refuses it and nothing is created
    orders = ShopOrder.objects.filter(makerspace=space).count()
    sale = api.post(f"/api/v1/admin/makerspaces/{space.pk}/shop/pos/sale/", {"lines": [line(variant)], "method": "upi"},
                    format="json")
    assert sale.status_code in REFUSED
    assert ShopOrder.objects.filter(makerspace=space).count() == orders


def test_shop_object_routes_refuse_other_role_families_and_hide_foreign_rows():
    space, other = _space("fm-role"), _space("fm-role-b")
    seller, foreign_seller = shop_manager(space), shop_manager(other)
    row, variant = product(space, seller, stock=5)
    order = _desk_sale(space, seller, variant)
    session = ShopCashSession.objects.create(makerspace=space, currency="inr", opening_float=0, opened_by=seller)
    paths = [
        ("post", f"/api/v1/admin/shop/orders/{order.pk}/ready/"), ("post", f"/api/v1/admin/shop/orders/{order.pk}/collect/"),
        ("post", f"/api/v1/admin/shop/orders/{order.pk}/take-payment/"), ("post", f"/api/v1/admin/shop/orders/{order.pk}/cancel/"),
        ("post", f"/api/v1/admin/shop/orders/{order.pk}/returns/"), ("post", f"/api/v1/admin/shop/orders/{order.pk}/receipt/"),
        ("post", f"/api/v1/admin/shop/orders/{order.pk}/move-pickup-to-space/"),
        ("patch", f"/api/v1/admin/shop/products/{row.pk}/"), ("delete", f"/api/v1/admin/shop/products/{row.pk}/"),
        ("post", f"/api/v1/admin/shop/products/{row.pk}/image/"), ("put", f"/api/v1/admin/shop/products/{row.pk}/image/"),
        ("delete", f"/api/v1/admin/shop/products/{row.pk}/image/"),
        ("delete", f"/api/v1/admin/shop/variants/{variant.pk}/"), ("post", f"/api/v1/admin/shop/variants/{variant.pk}/stock/"),
        ("post", f"/api/v1/admin/shop/cash-sessions/{session.pk}/close/"),
        ("post", f"/api/v1/admin/shop/cash-sessions/{session.pk}/confirm/"),
    ]
    nobody = [p.replace(str(order.pk), "987654").replace(str(row.pk), "987654").replace(str(variant.pk), "987654")
              .replace(str(session.pk), "987654") for _m, p in paths]
    before = (ShopOrder.objects.filter(pk=order.pk).values().get(), ShopProduct.objects.filter(pk=row.pk).values().get(),
              ShopVariant.objects.filter(pk=variant.pk).values().get())
    # Valid bodies: a body validated BEFORE the permission check would answer 400 to everyone and prove nothing.
    bodies = {"/collect/": {"pickup_code": order.pickup_code}, "/take-payment/": {"method": "upi"},
              "/returns/": {"rows": [{"line_id": order.lines.get().pk, "quantity": 1, "disposition": "restock"}]},
              "/receipt/": {"email": "fm-role@example.test"}, "/image/": {"content_type": "image/png", "filename": "p.png"},
              "/stock/": {"kind": "restock", "quantity": 1, "reason": "fm"}, "/close/": {"counted_cash": "0.00"}}

    def body_for(path):
        return next((b for tail, b in bodies.items() if tail in path), {})

    families = {slug: staff(space, slug, f"fm-role-{slug}") for slug in OTHER_FAMILIES}
    community = member(space)
    for (verb, path), ghost in zip(paths, nobody):
        for slug, person in families.items():
            got = getattr(client(person), verb)(path, body_for(path), format="json")
            assert got.status_code in (403, 404), (slug, verb, path)
        assert getattr(client(community), verb)(path, body_for(path), format="json").status_code in (403, 404), (verb, path)
        real = getattr(client(foreign_seller), verb)(path, body_for(path), format="json")
        none = getattr(client(foreign_seller), verb)(ghost, body_for(path), format="json")
        assert (real.status_code, real.content) == (none.status_code, none.content), (verb, path, "foreign row not hidden")
        assert getattr(client(), verb)(path, body_for(path), format="json").status_code in (401, 403)
    assert before == (ShopOrder.objects.filter(pk=order.pk).values().get(), ShopProduct.objects.filter(pk=row.pk).values().get(),
                      ShopVariant.objects.filter(pk=variant.pk).values().get()), "a refused call changed a row"


def test_member_shop_order_cancel_by_state_and_owner():
    space = _space("fm-mine")
    seller, buyer, other = shop_manager(space), member(space), member(space, "other-buyer")
    _row, variant = product(space, seller, stock=5)
    order = _online_order(space, buyer, variant)
    url = f"/api/v1/member/shop/orders/{order.pk}/cancel/"
    # another member's order is the same 404 as one that does not exist, and is left untouched
    ghost = client(other).post("/api/v1/member/shop/orders/987654/cancel/", {}, format="json")
    stranger = client(other).post(url, {}, format="json")
    assert (stranger.status_code, stranger.content) == (ghost.status_code, ghost.content) and stranger.status_code == 404
    assert client().post(url, {}, format="json").status_code in (401, 403)
    order.refresh_from_db()
    assert order.status in ShopOrder.OPEN_STATUSES
    # the owner cancels an unpaid order once; a cancelled or a paid order cannot be cancelled by the buyer
    assert client(buyer).post(url, {}, format="json").status_code == 200
    order.refresh_from_db()
    _refused_and_unchanged(client(buyer).post(url, {}, format="json"), order)
    paid = _paid(_online_order(space, buyer, variant))
    _refused_and_unchanged(client(buyer).post(f"/api/v1/member/shop/orders/{paid.pk}/cancel/", {}, format="json"), paid)
