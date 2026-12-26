"""Payments audit 0.12.0 B-10: a double submit with the same Idempotency-Key places ONE order."""

from datetime import timedelta
from unittest import mock

import pytest
from django.utils import timezone

from apps.accounts.models_email import EmailVerificationChallenge
from apps.payments.models import Payment
from apps.shop.models import ShopOrder

from .helpers import client, line, manager, member, product, shop_space, switch

pytestmark = pytest.mark.django_db
URL = "/api/v1/public/m/{slug}/shop/orders/"


def _place(space, who, variant, key=None):
    extra = {"HTTP_IDEMPOTENCY_KEY": key} if key else {}
    return client(who).post(URL.format(slug=space.slug), {"lines": [line(variant, 1)]}, format="json", **extra)


def test_the_same_key_returns_the_first_order_and_one_charge():
    space = shop_space("idem-a", "shop.online", "shop.holds")
    _row, variant = product(space, manager(space), price="10.00", stock=5)
    buyer = member(space)
    first = _place(space, buyer, variant, key="order-key-1")
    second = _place(space, buyer, variant, key="order-key-1")
    assert first.status_code == 201 and second.status_code == 201
    assert first.json()["order"]["id"] == second.json()["order"]["id"]
    assert ShopOrder.objects.filter(makerspace=space).count() == 1
    assert Payment.objects.filter(makerspace=space, subject_type="shop_order").count() == 1


def test_without_a_key_two_submits_are_two_orders():
    space = shop_space("idem-b", "shop.online", "shop.holds")
    _row, variant = product(space, manager(space), price="10.00", stock=5)
    buyer = member(space)
    assert _place(space, buyer, variant).status_code == 201
    assert _place(space, buyer, variant).status_code == 201
    assert ShopOrder.objects.filter(makerspace=space).count() == 2


def test_another_buyers_key_is_refused_not_leaked():
    space = shop_space("idem-c", "shop.online", "shop.holds")
    _row, variant = product(space, manager(space), price="10.00", stock=5)
    assert _place(space, member(space), variant, key="shared-key").status_code == 201
    stranger = _place(space, member(space, "stranger"), variant, key="shared-key")
    assert stranger.status_code == 409 and stranger.json()["code"] == "idempotency_key_reused"


CODE = "123456"


def _guest_shop(slug):
    space = shop_space(slug, "shop.online", "shop.holds", "shop.guest_checkout")
    _row, variant = product(space, manager(space), price="10.00", stock=5)
    return space, variant


def _send_code(space, email):
    from apps.hardware_requests.contact_verification import issue_code

    with mock.patch("apps.hardware_requests.contact_verification._generate_otp", return_value=CODE), \
            mock.patch("apps.integrations.email.send_email_verification_otp", return_value=True):
        issue_code(space, email)


def _guest(space, variant, *, key, email="g@example.test", quantity=1, code=CODE):
    body = {"lines": [line(variant, quantity)], "guest_name": "Gee", "guest_email": email, "email_code": code}
    return client().post(URL.format(slug=space.slug), body, format="json", HTTP_IDEMPOTENCY_KEY=key)


def test_a_guest_retry_after_the_code_was_spent_returns_the_first_order():
    space, variant = _guest_shop("idem-guest")
    _send_code(space, "g@example.test")
    first = _guest(space, variant, key="guest-key")
    second = _guest(space, variant, key="guest-key")
    assert first.status_code == 201 and second.status_code == 201, second.content
    assert first.json()["order"]["id"] == second.json()["order"]["id"]
    assert ShopOrder.objects.filter(makerspace=space).count() == 1


def test_the_key_alone_never_discloses_a_guest_order():
    space, variant = _guest_shop("idem-guest-leak")
    _send_code(space, "g@example.test")
    assert _guest(space, variant, key="guest-key").status_code == 201
    for retry in (_guest(space, variant, key="guest-key", code="000000"),
                  _guest(space, variant, key="guest-key", quantity=2),
                  _guest(space, variant, key="guest-key", email="other@example.test")):
        assert retry.status_code == 400 and "order" not in retry.json()
    _send_code(space, "other@example.test")
    stranger = _guest(space, variant, key="guest-key", email="other@example.test")
    assert stranger.status_code == 409 and stranger.json()["code"] == "idempotency_key_reused"


def test_a_refused_basket_leaves_the_guest_code_usable():
    space, variant = _guest_shop("idem-guest-refused")
    _send_code(space, "g@example.test")
    assert _guest(space, variant, key="k1", quantity=9).status_code == 409  # only 5 in stock
    switch(space, "shop.guest_checkout")
    assert _guest(space, variant, key="k2").status_code == 201


def test_the_same_key_with_a_new_code_returns_the_first_order():
    """The page keeps its key when the code it retries with has expired (backend-B23 r2 F3)."""
    space, variant = _guest_shop("idem-guest-newcode")
    _send_code(space, "g@example.test")
    first = _guest(space, variant, key="guest-key")
    # A new code is only mailed once the resend cooldown is over.
    EmailVerificationChallenge.objects.update(last_sent_at=timezone.now() - timedelta(minutes=5))
    _send_code(space, "g@example.test")
    second = _guest(space, variant, key="guest-key")
    assert first.status_code == 201 and second.status_code == 201, second.content
    assert first.json()["order"]["id"] == second.json()["order"]["id"]
    assert ShopOrder.objects.filter(makerspace=space).count() == 1


def test_a_key_kept_after_a_refusal_places_the_changed_basket():
    """The page keeps its key after a refusal; a refused order stores nothing, so the same key with changed contents
    places a new order: no old answer, no mismatch (line-web-04a r2, settling GuestShopEdits)."""
    space, variant = _guest_shop("idem-guest-kept")
    _send_code(space, "g@example.test")
    assert _guest(space, variant, key="kept-key", quantity=9).status_code == 409  # only 5 in stock: refused
    placed = _guest(space, variant, key="kept-key", quantity=1)
    assert placed.status_code == 201, placed.content
    assert ShopOrder.objects.get(makerspace=space).lines.get().quantity == 1
