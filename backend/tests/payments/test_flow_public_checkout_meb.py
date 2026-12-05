"""MONEY-EVT-B (decision 1226): the two public checkout routes by state, with the online rail seeded in TEST mode.

No real provider is ever called: the Stripe client functions are replaced by the recording double the ledger tests use
(`configure`), and the shop's hosted-checkout URL by a fixed test URL. A refusal asserts the exact status and code, that the
double was not called, and that the charge / order row is exactly as it was.
"""
from datetime import timedelta
from unittest import mock

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.payments.donations.identity import STATUS_SALT, link_token
from apps.payments.donations.models import Donation
from apps.payments.models import Payment
from apps.shop.models import ShopOrder
from tests.payments.ledger_fixtures_cx11b_g5 import seed
from tests.payments_rail.ports_cx11b_g5 import configure
from tests.shop.test_guest_checkout_restart_duxa import RAIL, _guest_order

pytestmark = pytest.mark.django_db


def _gift(s, status):
    gift = Donation.objects.create(makerspace=s.space, donor=None, donor_name="Meb giver", donor_email="meb@example.test",
                                   amount="10.00", currency="inr", created_by=s.actor, status="pending")
    payment = Payment.objects.create(makerspace=s.space, subject_type="donation", subject_id=gift.pk, member=None,
                                     amount="10.00", currency="inr", created_by=s.actor, provider="unclaimed", status=status)
    return gift, payment, reverse("public-donation-checkout", kwargs={"token": link_token(gift, "access_secret", STATUS_SALT)})


def test_a_guests_donation_checkout_opens_for_a_pending_charge_and_is_refused_exactly_once_it_is_not(monkeypatch):
    s = seed(False)
    s.space.enabled_features += ["payments.donations"]
    s.space.save(update_fields=["enabled_features"])
    rail = configure(s, monkeypatch)
    pending, pending_payment, url = _gift(s, "pending")
    live = APIClient().post(url)
    assert live.status_code == 200 and live.data["checkout_url"] == "https://checkout.example.test/g5"
    assert [call[0] for call in rail.calls] == ["checkout"]
    assert Payment.objects.get(pk=pending_payment.pk).external_order_id == "cs_g5"

    for status in ("canceled", "paid_offline", "paid_online", "waived"):
        _gift_row, payment, closed_url = _gift(s, status)
        before = Payment.objects.filter(pk=payment.pk).values().get()
        closed = APIClient().post(closed_url)
        assert (closed.status_code, closed.data["code"]) == (503, "payments_unavailable"), status
        assert closed.data["id"] == _gift_row.pk and not closed.data.get("checkout_url")
        assert Payment.objects.filter(pk=payment.pk).values().get() == before, status
    assert [call[0] for call in rail.calls] == ["checkout"]  # no provider call for any closed charge


def test_a_guests_shop_checkout_restarts_for_a_payable_order_and_refuses_the_rest_exactly():
    space, order, token = _guest_order("meb-shop-checkout")
    url = reverse("public-shop-order-checkout", kwargs={"makerspace_slug": space.slug, "token": token})

    def restart(rail=True):
        with mock.patch(RAIL[0], return_value=rail), mock.patch(RAIL[1], return_value=rail), \
                mock.patch(RAIL[2], return_value=rail), \
                mock.patch("apps.payments.services.create_checkout_url", return_value="https://pay.example/again"):
            return APIClient().post(url)

    live = restart()
    assert live.status_code == 200 and live.json() == {"checkout_url": "https://pay.example/again"}
    assert AuditLog.objects.filter(action="shop.checkout_restarted", makerspace=space).count() == 1
    order.refresh_from_db()
    assert order.status in ("held", "awaiting_payment")

    for change, label in (({"expires_at": timezone.now() - timedelta(minutes=1)}, "expired"),
                          ({"expires_at": timezone.now() + timedelta(minutes=5), "status": "cancelled"}, "cancelled"),
                          ({"status": "paid"}, "paid")):
        ShopOrder.objects.filter(pk=order.pk).update(**change)
        before = ShopOrder.objects.filter(pk=order.pk).values().get()
        closed = restart()
        assert (closed.status_code, closed.json()["code"]) == (409, "order_not_payable"), label
        assert ShopOrder.objects.filter(pk=order.pk).values().get() == before, label
    assert AuditLog.objects.filter(action="shop.checkout_restarted", makerspace=space).count() == 1
