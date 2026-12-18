"""DEFECTS-UXA B1: a guest restarts the online checkout of an unpaid order from its status link."""

from datetime import timedelta
from unittest import mock

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.shop.models import ShopOrder

from .helpers import client, line, manager, product, shop_space, switch

pytestmark = pytest.mark.django_db
URL = "/api/v1/public/m/{slug}/shop/{tail}"
RAIL = ("apps.shop.checkout.online_rail", "apps.shop.gates.online_rail", "apps.shop.checkout_restart.online_rail")


def _guest_order(slug):
    space = shop_space(slug, "shop.online", "shop.holds", "shop.guest_checkout", "payments.enabled", "payments.shop")
    switch(space, modules=("payments",))
    _row, variant = product(space, manager(space), stock=3)
    with mock.patch(RAIL[0], return_value=True), mock.patch(RAIL[1], return_value=True), \
            mock.patch("apps.payments.services.create_checkout_url", return_value=""), \
            mock.patch("apps.hardware_requests.contact_verification.consume_code"):
        placed = client().post(URL.format(slug=space.slug, tail="orders/"), {
            "lines": [line(variant)], "guest_name": "Gee", "guest_email": "g@example.test", "email_code": "1"},
            format="json")
    assert placed.status_code == 201, placed.content
    return space, ShopOrder.objects.get(pk=placed.json()["order"]["id"]), placed.json()["status_token"]


def _restart(space, token, url="https://pay.example/again", rail=True):
    with mock.patch(RAIL[0], return_value=rail), mock.patch(RAIL[1], return_value=rail), \
            mock.patch(RAIL[2], return_value=rail), \
            mock.patch("apps.payments.services.create_checkout_url", return_value=url):
        return client().post(URL.format(slug=space.slug, tail=f"orders/{token}/checkout/"))


def test_a_guest_restarts_checkout_from_the_status_token_and_it_is_audited():
    space, order, token = _guest_order("duxa-b1a")
    response = _restart(space, token)
    assert response.status_code == 200, response.content
    assert response.json() == {"checkout_url": "https://pay.example/again"}
    assert AuditLog.objects.filter(action="shop.checkout_restarted", makerspace=space).count() == 1
    order.refresh_from_db()
    assert order.status in ("held", "awaiting_payment")


def test_restart_is_refused_when_the_order_is_paid_cancelled_or_expired():
    space, order, token = _guest_order("duxa-b1b")
    ShopOrder.objects.filter(pk=order.pk).update(expires_at=timezone.now() - timedelta(minutes=1))
    assert _restart(space, token).json()["code"] == "order_not_payable"
    ShopOrder.objects.filter(pk=order.pk).update(expires_at=timezone.now() + timedelta(minutes=5), status="cancelled")
    assert _restart(space, token).json()["code"] == "order_not_payable"
    ShopOrder.objects.filter(pk=order.pk).update(status="paid")
    response = _restart(space, token)
    assert response.status_code == 409 and response.json()["code"] == "order_not_payable"
    assert not AuditLog.objects.filter(action="shop.checkout_restarted").exists()


def test_restart_is_refused_when_online_payments_are_off():
    space, _order, token = _guest_order("duxa-b1c")
    response = _restart(space, token, rail=False)
    assert response.status_code == 409 and response.json()["code"] == "order_not_payable"


def test_a_provider_failure_is_a_typed_503():
    space, _order, token = _guest_order("duxa-b1d")
    response = _restart(space, token, url="")
    assert response.status_code == 503 and response.json()["code"] == "checkout_unavailable"


def test_unknown_and_foreign_tokens_answer_the_same_404():
    space, _order, token = _guest_order("duxa-b1e")
    other = shop_space("duxa-b1f", "shop.online")
    forged = client().post(URL.format(slug=space.slug, tail="orders/forged/checkout/"))
    foreign = client().post(URL.format(slug=other.slug, tail=f"orders/{token}/checkout/"))
    assert forged.status_code == foreign.status_code == 404
    assert forged.json() == foreign.json()
