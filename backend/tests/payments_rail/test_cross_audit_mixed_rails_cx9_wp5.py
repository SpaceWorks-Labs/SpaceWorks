"""Checkout and native intent compete for the same platform allowance."""
import pytest
from django.db import connection

from apps.audit.models import AuditLog
from apps.payments.models import Payment, Refund
from tests.makerspaces.test_daily_delivery_creator_races_cx7 import race
from tests.payments.route_support_cx11b_g5 import no_domain_writes
from tests.payments.test_rail_limits_cx7_p4b import KEYS, post, setup

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_payments, pytest.mark.area_payments_ledger]


@pytest.mark.parametrize("key", KEYS)
def test_checkout_and_native_intent_share_the_last_platform_slot(key, settings, monkeypatch):
    if connection.vendor != "postgresql":
        pytest.skip("Requires PostgreSQL row locks")
    space, rows, clients, calls = setup(key, "android", settings, monkeypatch)
    rails = ["checkout", "native"]
    results = race(lambda index: post(clients[index], rows[index], rails[index]))
    assert sorted(response.status_code for response in results) == [200, 409]
    winner = next(index for index, response in enumerate(results) if response.status_code == 200)
    loser = 1 - winner
    assert results[loser].json()["code"] == "platform_rail_limit_reached"
    assert calls == [str(rows[winner].pk)]
    rows[winner].refresh_from_db()
    rows[loser].refresh_from_db()
    assert rows[winner].online_rail == ("checkout" if winner == 0 else "native_payment_intent")
    assert (rows[loser].status, rows[loser].amount, rows[loser].online_rail,
            rows[loser].stripe_payment_intent_id, rows[loser].stripe_checkout_session_id) == (
        "pending", rows[winner].amount, None, None, None)
    assert Payment.objects.filter(makerspace=space).count() == 2
    assert Refund.objects.filter(payment__makerspace=space).count() == 0
    assert AuditLog.objects.filter(makerspace=space, action="payment.checkout_created").count() == (1 if winner == 0 else 0)
    assert AuditLog.objects.filter(makerspace=space, action="payment.mobile_intent_created").count() == (1 if winner == 1 else 0)
    before = list(Payment.objects.order_by("pk").values()), list(AuditLog.objects.order_by("pk").values())
    with no_domain_writes():
        refused = post(clients[loser], rows[loser], rails[loser])
    assert (refused.status_code, refused.json()["code"]) == (409, "platform_rail_limit_reached")
    assert (list(Payment.objects.order_by("pk").values()), list(AuditLog.objects.order_by("pk").values())) == before
    assert calls == [str(rows[winner].pk)]
