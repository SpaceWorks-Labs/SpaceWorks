""""Receipt sent" only when it was, and each reason otherwise (backend-B23 r2 F2, decision 2224)."""
import pytest
from django.core.cache import cache

from apps.integrations.mail_throttles import MailResendThrottle
from apps.integrations.email_preferences import address_hash
from apps.integrations.models import EmailLog
from apps.integrations.models_suppression import EmailSuppression
from apps.makerspaces.module_install import uninstall_module
from apps.shop.models import ShopOrder
from apps.shop.services_pos import pos_sale

from .helpers import client, line, manager, member, product, shop_space

pytestmark = pytest.mark.django_db


def _sale(slug, **extra):
    space = shop_space(slug, "shop.receipts")
    actor = manager(space)
    _, variant = product(space, actor, stock=5, price="100")
    order = pos_sale(space, actor=actor, lines=[line(variant)], method="upi", reference="R", **extra)
    return space, actor, order, variant


def _send(actor, order, email=""):
    path = f"/api/v1/admin/shop/orders/{order.pk}/receipt/"
    response = client(actor).post(path, {"email": email, "confirm_other_address": True} if email else {}, format="json")
    assert response.status_code == 200, response.content
    return response.json()


def _block(space, address):
    EmailSuppression.objects.create(makerspace=space, address_hash=address_hash(space.pk, address))


def test_the_email_module_off_is_reported():
    space, actor, order, _ = _sale("b23-off")
    uninstall_module(space, "email")
    assert _send(actor, order, "a@example.test") == {"sent": False, "reason": "email_off"}


def test_a_blocked_address_is_reported_and_the_sale_still_stands():
    space = shop_space("b23-blocked", "shop.receipts")
    actor = manager(space)
    _, variant = product(space, actor, stock=5, price="100")
    _block(space, "dead@example.test")
    order = pos_sale(space, actor=actor, lines=[line(variant)], method="upi", reference="R",
                     receipt_email="dead@example.test")
    assert order.status == "collected"
    assert order.receipt_delivery == {"sent": False, "reason": "address_blocked"}


def test_a_member_is_mailed_directly_whatever_the_payments_matrix_says(mailoutbox):
    space = shop_space("b23-member", "shop.receipts")
    actor = manager(space)
    buyer = member(space)
    _, variant = product(space, actor, stock=5, price="100")
    order = pos_sale(space, actor=actor, lines=[line(variant)], member=buyer, method="upi", reference="R")
    mailoutbox.clear()
    assert _send(actor, order) == {"sent": True, "reason": ""}
    assert [mail.to for mail in mailoutbox] == [[buyer.email]]


def test_only_the_orders_own_guest_address_gets_the_status_link(mailoutbox):
    _space, actor, order, _ = _sale("b23-link", receipt_email="own@example.test")
    # An online guest proved this address with a code; a desk address is replaced by a confirmed correction.
    ShopOrder.objects.filter(pk=order.pk).update(channel=ShopOrder.Channel.ONLINE, pickup_at="space")
    order.refresh_from_db()
    mailoutbox.clear()
    cache.clear()  # past the two-minute pause: the sale itself already mailed this address
    assert _send(actor, order, "own@example.test")["sent"]
    assert _send(actor, order, "other@example.test")["sent"]
    bodies = {mail.to[0]: mail.body for mail in mailoutbox}
    assert "shop/order" in bodies["own@example.test"]
    assert "shop/order" not in bodies["other@example.test"]
    assert not EmailLog.objects.filter(event="shop_order_receipt").exclude(text_body="").exists()


def test_an_unpaid_order_is_not_called_paid(mailoutbox):
    from .helpers import payment_for

    # A real unpaid order: a paid sale cannot be turned back (a terminal payment is immutable).
    space = shop_space("b23-unpaid", "shop.online", "shop.holds", "shop.receipts")
    actor = manager(space)
    _, variant = product(space, actor, stock=5, price="100")
    placed = client(member(space)).post(f"/api/v1/public/m/{space.slug}/shop/orders/", {"lines": [line(variant)]},
                                        format="json")
    assert placed.status_code == 201, placed.content
    order = ShopOrder.objects.get(pk=placed.json()["order"]["id"])
    assert payment_for(order).status == "pending"
    mailoutbox.clear()
    assert _send(actor, order, "a@example.test")["sent"]
    assert "not paid yet" in mailoutbox[-1].body


def test_another_address_needs_a_confirmation_and_the_same_one_waits(mailoutbox):
    space = shop_space("b23-other", "shop.receipts")
    actor = manager(space)
    buyer = member(space)
    _, variant = product(space, actor, stock=5, price="100")
    order = pos_sale(space, actor=actor, lines=[line(variant)], member=buyer, method="upi", reference="R")
    path = f"/api/v1/admin/shop/orders/{order.pk}/receipt/"
    mailoutbox.clear()
    refused = client(actor).post(path, {"email": "other@example.test"}, format="json")
    assert (refused.status_code, refused.json()["code"]) == (409, "confirm_other_address") and not mailoutbox
    assert _send(actor, order, "other@example.test") == {"sent": True, "reason": ""}
    again = _send(actor, order, "OTHER@example.test")
    assert again["reason"] == "already_sent" and again["sent_at"]
    assert _send(actor, order) == {"sent": True, "reason": ""}  # their own address goes at once
    assert len(mailoutbox) == 2


def test_the_resend_route_is_throttled_but_printing_is_not(monkeypatch):
    space, actor, order, _ = _sale("b23-throttle")
    monkeypatch.setattr(MailResendThrottle, "rate", "1/hour", raising=False)
    path = f"/api/v1/admin/shop/orders/{order.pk}/receipt/"
    assert client(actor).post(path, {"email": "a@example.test"}, format="json").status_code == 200
    assert client(actor).post(path, {"email": "a@example.test"}, format="json").status_code == 429
    assert client(actor).get(path).status_code == 200



def test_a_corrected_desk_address_takes_the_place_of_the_typo(mailoutbox):
    space, actor, order, _ = _sale("b23-typo", receipt_email="asha@exmaple.test")
    mailoutbox.clear()
    assert _send(actor, order, "asha@example.test")["sent"]
    cache.clear()  # past the two-minute pause
    assert _send(actor, order)["sent"]
    assert [mail.to for mail in mailoutbox] == [["asha@example.test"]] * 2
    assert "/shop/order" in mailoutbox[-1].body


def test_an_online_guest_keeps_the_address_they_proved(mailoutbox):
    space, actor, order, _ = _sale("b23-online", receipt_email="asha@example.test")
    ShopOrder.objects.filter(pk=order.pk).update(channel=ShopOrder.Channel.ONLINE, pickup_at="space")
    assert _send(actor, order, "other@example.test")["sent"]
    order.refresh_from_db()
    assert order.guest_email == "asha@example.test"
