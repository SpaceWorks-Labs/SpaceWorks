"""WP5 round 2: raw basket limits and local-member versus outsider refusals."""
from decimal import Decimal

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.models import EmailVerificationChallenge
from apps.audit.models import AuditLog
from apps.payments.models import ManualSettlement
from apps.shop.models import ShopOrder, ShopProduct
from apps.shop.services_catalogue import move_stock
from tests.fixed_roles.helpers import staff_account
from tests.modules.switch_matrix_object_helpers import client_for
from tests.payments.route_support_cx11b_g5 import no_domain_writes, personal_client
from tests.shop.helpers import line, payment_for
from tests.shop.route_fixtures_cx11b_g5 import seed
from tests.shop.test_cross_audit_order_conditions_cx9_wp5 import snapshot

pytestmark = [pytest.mark.django_db, pytest.mark.area_shop, pytest.mark.area_payments_ledger]


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("role", ["member", "inventory_manager", "machine_manager", "event_manager",
    "booking_manager", "handover", "technician", "fundraising"])
@pytest.mark.parametrize("operation,method", [("admin-shop-products", "get"),
    ("admin-shop-products", "post"), ("admin-shop-pos-quote", "post"), ("admin-shop-pos-sale", "post")])
def test_local_member_missing_shop_action_is_403_and_foreign_member_has_no_standing(native, role, operation, method):
    s = seed(False)
    local = staff_account(s.space, "wp5-shop-role-" + role, role)
    caller = personal_client(local, s.space, native) if role == "member" else client_for(local, s.space, native)
    url = reverse(operation, kwargs={"makerspace_id": s.space.pk})
    body = {"name": "Unauthorized product", "lines": [line(s.variant)], "method": "cash"}
    modules = list(s.space.enabled_modules)
    before = snapshot()
    for disabled in (False, True, False):
        s.space.enabled_modules = [key for key in modules if key != "shop"] if disabled else modules
        s.space.save(update_fields=["enabled_modules"])
        with no_domain_writes():
            response = caller.get(url) if method == "get" else caller.post(url, body, format="json")
        # 733/1233: a plain member has no staff standing, so the enabled answer is the missing-id 404; staff keep 403.
        enabled = (404, "not_found") if role == "member" and not native else (403, "permission_denied")  # native: route-class 403
        native_member = role == "member" and native  # the route-class gate refuses a native member 403 before any switch
        assert (response.status_code, response.json()["code"]) == (
            (403, "permission_denied") if native_member else (404, "module_disabled") if disabled else enabled)
        assert snapshot() == before
    # This is the foreign browser fixture; its view-layer lookup is concealed.
    with no_domain_writes():
        foreign = s.foreign.get(url) if method == "get" else s.foreign.post(url, body, format="json")
    assert (foreign.status_code, foreign.json()["code"]) == (404, "not_found")
    assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("roles", [("space_manager",), ("shop_manager",), ("handover", "shop_manager")])
@pytest.mark.parametrize("operation,method", [("admin-shop-products", "get"),
    ("admin-shop-products", "post"), ("admin-shop-pos-quote", "post"), ("admin-shop-pos-sale", "post")])
def test_shop_authorized_role_set_keeps_exact_catalogue_quote_and_sale_results(native, roles, operation, method):
    s = seed(False)
    actor = staff_account(s.space, "wp5-shop-authorized-" + "-".join(roles), *roles)
    caller = client_for(actor, s.space, native)
    url = reverse(operation, kwargs={"makerspace_id": s.space.pk})
    body = {"name": "WP5 permitted product", "price": "2.50"} if operation == "admin-shop-products" else {
        "lines": [line(s.variant)], "method": "upi", "reference": "WP5-ROLE-SALE"}
    if method == "get" or operation.endswith("quote"):
        before = snapshot()
        with no_domain_writes():
            response = caller.get(url) if method == "get" else caller.post(url, body, format="json")
        assert response.status_code == 200
        if method == "get":
            assert (response.json()["count"], [row["id"] for row in response.json()["results"]]) == (1, [s.product.pk])
        else:
            assert (Decimal(response.json()["total"]), response.json()["currency"]) == (Decimal("12.50"), "inr")
        assert snapshot() == before
    else:
        response = caller.post(url, body, format="json")
        assert response.status_code == 201
        if operation == "admin-shop-products":
            created = ShopProduct.objects.get(pk=response.json()["id"])
            assert (created.makerspace_id, created.name, created.variants.get().price) == (
                s.space.pk, "WP5 permitted product", Decimal("2.50"))
            assert ShopProduct.objects.filter(makerspace=s.space).count() == 2
            assert AuditLog.objects.filter(makerspace=s.space, action="shop.product_created", target_id=str(created.pk)).count() == 1
        else:
            order = ShopOrder.objects.get(pk=response.json()["id"])
            payment = payment_for(order)
            assert (order.status, payment.status, payment.amount) == ("collected", "paid_offline", Decimal("12.50"))
            assert ManualSettlement.objects.get(payment=payment).reference == "WP5-ROLE-SALE"
            s.variant.refresh_from_db()
            assert (s.variant.on_hand, s.variant.held) == (7, 0)
            assert AuditLog.objects.filter(makerspace=s.space, action="shop.pos_sale").count() == 1


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("operation", ["admin-shop-pos-quote", "admin-shop-pos-sale", "public-shop-orders"])
def test_raw_fifty_lines_admitted_and_fifty_one_refused_before_any_write(native, operation):
    s = seed(native)
    move_stock(s.variant, actor=s.actor, kind="restock", quantity=100, reason="WP5 raw-line boundary")
    public = operation == "public-shop-orders"
    caller = s.buyer_client if public else s.client
    kwargs = {"makerspace_slug": s.space.slug} if public else {"makerspace_id": s.space.pk}
    url = reverse(operation, kwargs=kwargs)
    body = {"lines": [line(s.variant)] * 51, "method": "upi"}
    before = snapshot()
    with no_domain_writes():
        refused = caller.post(url, body, format="json")
    assert refused.status_code == 400
    assert refused.json() == {"lines": {"non_field_errors": ["Ensure this field has no more than 50 elements."]}}
    assert snapshot() == before
    body["lines"] = body["lines"][:50]
    accepted = caller.post(url, body, format="json")
    if operation.endswith("quote"):
        assert accepted.status_code == 200
        assert [(row["variant_id"], row["quantity"]) for row in accepted.json()["lines"]] == [(s.variant.pk, "50.000")]
        assert Decimal(accepted.json()["total"]) == Decimal("625")
        assert snapshot() == before
    else:
        assert accepted.status_code == 201
        order = ShopOrder.objects.get(makerspace=s.space)
        assert (order.lines.get().variant_id, order.lines.get().quantity, order.total) == (s.variant.pk, 50, Decimal("625"))
        payment = payment_for(order)
        assert (payment.amount, payment.provider, payment.status) == (
            Decimal("625"), "unclaimed", "pending" if public else "paid_offline")
        assert AuditLog.objects.filter(makerspace=s.space, action="shop.order_placed" if public else "shop.pos_sale").count() == 1


def test_guest_raw_limit_refusal_does_not_consume_email_proof_then_maximum_places_one_debt(monkeypatch):
    from apps.hardware_requests import contact_verification
    s = seed(False)
    move_stock(s.variant, actor=s.actor, kind="restock", quantity=100, reason="WP5 guest boundary")
    email = "wp5-raw-guest@example.test"
    monkeypatch.setattr(contact_verification, "_generate_otp", lambda: "123456")
    monkeypatch.setattr("apps.integrations.email.send_email_verification_otp", lambda *_args: True)
    contact_verification.issue_code(s.space, email)
    proof = EmailVerificationChallenge.objects.get(email=contact_verification.email_key(s.space, email))
    before, proof_before = snapshot(), EmailVerificationChallenge.objects.filter(pk=proof.pk).values().get()
    caller, url = APIClient(), reverse("public-shop-orders", kwargs={"makerspace_slug": s.space.slug})
    body = {"lines": [line(s.variant)] * 51, "guest_name": "Guest", "guest_email": email, "email_code": "123456"}
    with no_domain_writes():
        refused = caller.post(url, body, format="json")
    assert refused.status_code == 400
    assert refused.json() == {"lines": {"non_field_errors": ["Ensure this field has no more than 50 elements."]}}
    assert snapshot() == before
    assert EmailVerificationChallenge.objects.filter(pk=proof.pk).values().get() == proof_before
    body["lines"] = body["lines"][:50]
    accepted = caller.post(url, body, format="json")
    assert accepted.status_code == 201
    order = ShopOrder.objects.get(pk=accepted.json()["order"]["id"])
    assert (order.buyer_id, order.lines.get().quantity, order.total) == (None, 50, Decimal("625"))
    payment = payment_for(order)
    assert (payment.member_id, payment.amount, payment.provider, payment.status) == (None, Decimal("625"), "unclaimed", "pending")
    assert order.holds.get().quantity == 50
    assert AuditLog.objects.filter(makerspace=s.space, action="payment.created").count() == 1
