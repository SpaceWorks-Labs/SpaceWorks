"""Receipt availability and delivery failures preserve the sale and its ledger."""
from unittest.mock import Mock

import pytest
from django.core.cache import cache
from django.test import TestCase

from apps.audit.models import AuditLog
from apps.integrations.models import EmailLog, NotificationPreference
from apps.makerspaces.module_install import install_module, uninstall_module
from apps.payments.models import ManualSettlement
from apps.shop.models import ShopOrder
from apps.shop.receipts import email_receipt, receipt_payload
from apps.shop.services_pos import pos_sale
from apps.shop.webhooks import order_webhook
from tests.shop.helpers import client, line, manager, member, payment_for, product, shop_space, switch

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def inline_fanout(settings, monkeypatch):
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    monkeypatch.setattr("apps.integrations.notification_outbox.enqueue", lambda *_: None)
    monkeypatch.setattr("apps.integrations.dispatch_outbox._enqueue", lambda *_: None)


def sale(slug):
    space = shop_space(slug, "shop.receipts")
    actor = manager(space)
    _, variant = product(space, actor, stock=3, price="100")
    order = pos_sale(space, actor=actor, lines=[line(variant)], method="upi", reference="UTR-cx4")
    return space, actor, order


def test_receipt_capability_and_module_restore_the_same_sale_and_settlement():
    space, actor, order = sale("cx4-shop-receipt")
    from django.urls import reverse
    path = reverse("admin-shop-order-receipt", kwargs={"pk": order.pk})
    first = client(actor).get(path)
    assert first.status_code == 200, first.content
    switch(space, "shop.receipts", on=False)
    off = client(actor).get(path)
    assert (off.status_code, off.json()["code"]) == (404, "feature_disabled")
    switch(space, "shop.receipts")
    uninstall_module(space, "shop")
    removed = client(actor).get(path)
    assert (removed.status_code, removed.json()["code"]) == (404, "module_disabled")
    install_module(space, "shop")
    space.refresh_from_db()
    receipts_off = client(actor).get(path)
    assert (receipts_off.status_code, receipts_off.json()["code"]) == (404, "feature_disabled")
    switch(space, "shop.receipts")
    restored = client(actor).get(path)
    assert restored.status_code == 200
    assert restored.json() == first.json()
    payment = payment_for(order)
    assert ManualSettlement.objects.filter(payment=payment, method="upi", reference="UTR-cx4").count() == 1
    assert ShopOrder.objects.filter(pk=order.pk, status="collected").count() == 1


def test_email_receipt_saves_a_guest_address_once_and_audits_no_address(monkeypatch):
    space, actor, order = sale("cx4-shop-email")
    sent = {"sent": True, "reason": ""}
    typed = Mock(return_value=sent)
    monkeypatch.setattr("apps.shop.receipt_mail.send_receipt", typed)
    assert email_receipt(order, "guest@example.test", actor=actor) == sent
    assert email_receipt(order, "guest@example.test", actor=actor)["reason"] == "already_sent"
    assert email_receipt(order, "replacement@example.test", actor=actor, confirm_other=True) == sent
    order.refresh_from_db()
    assert order.guest_email == "replacement@example.test"  # a desk sale without a member: the correction stays
    assert list(AuditLog.objects.filter(makerspace=space, action="shop.receipt_emailed").order_by("pk")
                .values_list("meta", flat=True)) == [
        {"guest_email_saved": True, **sent}, {"guest_email_saved": False, "sent": False, "reason": "already_sent"},
        {"guest_email_saved": False, "other_address": True, "replaced_address": "g***@example.test", **sent}]
    # a corrected address goes at once; the same one waits
    assert [call.args[1] for call in typed.call_args_list] == ["guest@example.test", "replacement@example.test"]
    assert receipt_payload(order)["method"] == "upi"
    assert receipt_payload(order)["paid"] is True


def _receipt_mails(space):
    return EmailLog.objects.filter(makerspace=space, event="shop_order_receipt")


def test_each_resend_after_the_pause_is_a_new_mail_and_no_address_is_a_400():
    space, actor, order = sale("cx4-shop-resend")
    path = f"/api/v1/admin/shop/orders/{order.pk}/receipt/"
    empty = client(actor).post(path, {}, format="json")
    assert (empty.status_code, empty.json()["code"]) == (400, "receipt_no_address")
    for _ in range(2):
        cache.clear()  # past the two-minute pause
        with TestCase.captureOnCommitCallbacks(execute=True):
            assert client(actor).post(path, {"email": "walkin@example.test"}, format="json").json() == {"sent": True, "reason": ""}
    assert _receipt_mails(space).count() == 2


def test_a_desk_sale_sends_the_receipt_to_the_typed_address_without_changing_the_member():
    space = shop_space("cx4-shop-till", "shop.receipts")
    actor = manager(space)
    buyer = member(space)
    stored = buyer.email
    _, variant = product(space, actor, stock=3, price="100")
    with TestCase.captureOnCommitCallbacks(execute=True):
        order = pos_sale(space, actor=actor, lines=[line(variant)], member=buyer, method="upi", reference="R",
                         receipt_email="till@example.test")
    buyer.refresh_from_db()
    assert buyer.email == stored and not order.guest_email
    assert [row.to_email for row in _receipt_mails(space)] == ["till@example.test"]


def test_shop_webhook_insert_failure_is_safe_and_shop_off_does_not_dispatch(monkeypatch):
    space, actor, order = sale("cx4-shop-webhook")
    NotificationPreference.objects.update_or_create(makerspace=space, feature="payments", channel="webhook",
                                                    defaults={"enabled": True})
    dispatch = Mock(side_effect=RuntimeError("destination unavailable"))
    monkeypatch.setattr("apps.integrations.dispatch_channels.dispatch_channel", dispatch)
    assert order_webhook(order, "shop_order_ready_for_pickup") is False
    dispatch.assert_called_once()
    order.refresh_from_db()
    assert order.status == "collected"
    assert ManualSettlement.objects.filter(payment=payment_for(order)).count() == 1
    uninstall_module(space, "shop")
    order.makerspace = space
    assert order_webhook(order, "shop_order_ready_for_pickup") is False
    assert dispatch.call_count == 1
    install_module(space, "shop")
    order.makerspace = space
    dispatch.side_effect = None
    assert order_webhook(order, "shop_order_ready_for_pickup") is True
    assert dispatch.call_count == 2
