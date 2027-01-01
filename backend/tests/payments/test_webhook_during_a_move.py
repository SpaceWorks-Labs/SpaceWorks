"""Money a provider reports while a space is moving is refused so it is sent again, then recorded once."""
import hashlib
import hmac
import json
import time
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.makerspaces.models import Makerspace
from apps.payments.models import MakerspacePaymentSettings, Payment, ProcessedStripeEvent
from apps.tenant_migration.models_source_gate import SourceMigrationGate
from tests.payments.test_models import configured_settings

pytestmark = pytest.mark.django_db(transaction=True)


def _donation(slug):
    from apps.payments.donations.services import create_gift
    from tests.payments.test_audit_0120_seams_events_shop_membership_donations import _donor, _gift_space

    space = _gift_space(slug)
    _gift, payment = create_gift(space, _donor(space, slug + "-giver"), amount=Decimal("50.00"))
    return space, payment


def _order(slug):
    from tests.shop.helpers import line, manager, member, payment_for, product, shop_space
    from tests.shop.test_checkout_online import _order as place
    from apps.shop.models import ShopOrder

    space = shop_space(slug, "shop.online", "shop.holds")
    _row, variant = product(space, manager(space), price="250.00", stock=5)
    placed = place(space, member(space), [line(variant, 1)])
    assert placed.status_code == 201, placed.content
    return space, payment_for(ShopOrder.objects.get(pk=placed.json()["order"]["id"]))


def _membership(slug):
    from apps.payments.services import create_payment
    from tests.payments.account_helpers import make_payer
    from tests.payments.membership_rows import community_membership
    from tests.return_helpers import enable_online_rail, make_space

    space = make_space(slug)
    enable_online_rail(space, "membership")
    payer = make_payer(slug + "-payer", space)
    row = community_membership(space, payer)
    payment = create_payment(makerspace=space, subject_type=Payment.SubjectType.MAKERSPACE_MEMBERSHIP,
                             subject_id=row.pk, member=payer, amount=Decimal("5.00"), currency="usd",
                             created_by=payer)
    return space, payment


def _debt(subject, slug):
    space, payment = {"donation": _donation, "order": _order, "membership": _membership}[subject](slug)
    # The fixture writes a fresh settings row; a donation space already has one.
    MakerspacePaymentSettings.objects.filter(makerspace=space).delete()
    configured_settings(space)
    session = "cs_move_" + slug
    Payment.objects.filter(pk=payment.pk).update(provider=Payment.Provider.STRIPE,
                                                 stripe_checkout_session_id=session)
    payment.refresh_from_db()
    minor = int(payment.amount * 100)
    raw = json.dumps({"id": "evt_" + slug, "object": "event", "type": "checkout.session.completed", "data": {
        "object": {"id": session, "object": "checkout.session", "payment_status": "paid",
                   "payment_intent": "pi_" + slug, "amount_total": minor,
                   "currency": payment.currency.lower()}}}).encode()

    def deliver():
        stamp = int(time.time())
        signature = hmac.new(b"whsec_test_secret", str(stamp).encode() + b"." + raw, hashlib.sha256).hexdigest()
        return APIClient().post(reverse("stripe-webhook", args=[space.public_code]), raw,
                                content_type="application/json",
                                HTTP_STRIPE_SIGNATURE=f"t={stamp},v1={signature}")

    return space, payment, deliver


def _refused(payment, deliver):
    response = deliver()
    assert not 200 <= response.status_code < 300, response.content
    payment.refresh_from_db()
    assert payment.status == Payment.Status.PENDING
    assert not ProcessedStripeEvent.objects.filter(stripe_event_id=_event_id(payment)).exists()


def _event_id(payment):
    return "evt_" + payment.stripe_checkout_session_id.removeprefix("cs_move_")


@pytest.mark.parametrize("subject", ["donation", "order", "membership"])
def test_money_reported_while_the_space_is_closed_for_a_move_is_recorded_once_after_it_reopens(subject):
    space, payment, deliver = _debt(subject, "moving-" + subject)
    now = timezone.now()
    gate, _ = SourceMigrationGate.objects.update_or_create(makerspace=space, defaults={
        "state": "quiesced", "owner_id": uuid4(), "heartbeat_at": now,
        "lease_expires_at": now + timedelta(hours=1)})
    _refused(payment, deliver)
    # The move is stopped and the space opens again; the provider sends the same delivery again.
    SourceMigrationGate.objects.filter(pk=gate.pk).update(state="open", owner_id=None, heartbeat_at=None,
                                                          lease_expires_at=None)
    paid = AuditLog.objects.filter(action="payment.paid_online", target_id=str(payment.pk))
    for _again in range(2):
        assert deliver().status_code == 200
        payment.refresh_from_db()
        assert payment.status == Payment.Status.PAID_ONLINE
        assert paid.count() == 1
        assert ProcessedStripeEvent.objects.filter(stripe_event_id=_event_id(payment)).count() == 1


@pytest.mark.parametrize("lifecycle", ["importing", "aborted"])
def test_money_reported_to_a_copy_that_is_not_live_is_refused(lifecycle):
    space, payment, deliver = _debt("donation", "copy-" + lifecycle)
    Makerspace.objects.filter(pk=space.pk).update(lifecycle_state=lifecycle)
    _refused(payment, deliver)


def _stripe_event(event_id, kind, obj, **extra):
    return {"id": event_id, "object": "event", "type": kind, "data": {"object": obj}, **extra}


def _post_stripe(url, event, secret="whsec_test_secret"):
    raw = json.dumps(event).encode()
    stamp = int(time.time())
    signature = hmac.new(secret.encode(), str(stamp).encode() + b"." + raw, hashlib.sha256).hexdigest()
    return APIClient().post(url, raw, content_type="application/json",
                            HTTP_STRIPE_SIGNATURE=f"t={stamp},v1={signature}")


def _session(session, metadata):
    return {"id": session, "object": "checkout.session", "payment_status": "paid", "payment_intent": "pi_" + session,
            "amount_total": 1250, "currency": "usd", "metadata": metadata}


def _closed_gate(space, state="quiesced"):
    now = timezone.now()
    return SourceMigrationGate.objects.update_or_create(makerspace=space, defaults={
        "state": state, "owner_id": uuid4(), "heartbeat_at": now, "lease_expires_at": now + timedelta(hours=1)})[0]


def _open(gate):
    SourceMigrationGate.objects.filter(pk=gate.pk).update(state="open", owner_id=None, heartbeat_at=None,
                                                          lease_expires_at=None)


def _razorpay_debt(slug):
    from tests.census.settlement_world_census_D02 import settlement_world
    from tests.payments.test_razorpay_provider import sign

    space, _payer, payment = settlement_world(slug, vendor="razorpay")

    def deliver(event_id="evt_rzp_" + slug, order=None, notes=None):
        order = order or payment.external_order_id
        raw = json.dumps({"event": "order.paid", "payload": {
            "order": {"entity": {"id": order, "notes": notes or {}}},
            "payment": {"entity": {"id": "pay_" + order, "order_id": order, "amount": 1250, "currency": "INR"}}}}).encode()
        return APIClient().post(reverse("razorpay-webhook", args=[space.public_code]), raw,
                                content_type="application/json", HTTP_X_RAZORPAY_SIGNATURE=sign(raw),
                                HTTP_X_RAZORPAY_EVENT_ID=event_id)

    return space, payment, deliver


def test_razorpay_money_is_refused_during_a_move_and_recorded_once_after_it():
    space, payment, deliver = _razorpay_debt("moving-rzp")
    gate = _closed_gate(space)
    assert not 200 <= deliver().status_code < 300
    payment.refresh_from_db()
    assert payment.status == Payment.Status.PENDING
    _open(gate)
    for _again in range(2):
        assert deliver().status_code == 200
        payment.refresh_from_db()
        assert payment.status == Payment.Status.PAID_ONLINE
        assert AuditLog.objects.filter(action="payment.paid_online", target_id=str(payment.pk)).count() == 1


def _connect_debt(slug):
    from apps.payments.models import PlatformStripeConnectSettings
    from tests.payments.account_helpers import make_payer
    from apps.payments.services import create_payment
    from tests.payments.membership_rows import community_membership
    from tests.return_helpers import enable_online_rail, make_space

    platform = PlatformStripeConnectSettings.load()
    platform.set_stripe_secret_key("sk_platform")
    platform.set_stripe_webhook_secret("whsec_connect")
    platform.stripe_connect_client_id = "ca_platform"
    platform.save()
    space = make_space(slug)
    enable_online_rail(space, "membership")
    payer = make_payer(slug + "-payer", space)
    payment = create_payment(makerspace=space, subject_type=Payment.SubjectType.MAKERSPACE_MEMBERSHIP,
                             subject_id=community_membership(space, payer).pk, member=payer,
                             amount=Decimal("12.50"), currency="usd", created_by=payer)
    session = "cs_connect_" + slug
    Payment.objects.filter(pk=payment.pk).update(
        provider=Payment.Provider.STRIPE, stripe_provider=Payment.StripeProvider.CONNECT,
        stripe_connected_account_id="acct_" + slug, stripe_checkout_session_id=session)
    event = _stripe_event("evt_" + slug, "checkout.session.completed", _session(session, {}), account="acct_" + slug)

    def deliver():
        return _post_stripe(reverse("stripe-connect-webhook"), event, "whsec_connect")

    return space, payment, deliver


def test_connect_money_is_refused_during_a_move_and_recorded_once_after_it():
    space, payment, deliver = _connect_debt("moving-connect")
    gate = _closed_gate(space)
    assert not 200 <= deliver().status_code < 300
    payment.refresh_from_db()
    assert payment.status == Payment.Status.PENDING
    _open(gate)
    for _again in range(2):
        assert deliver().status_code == 200
        payment.refresh_from_db()
        assert payment.status == Payment.Status.PAID_ONLINE
        assert AuditLog.objects.filter(action="payment.paid_online", target_id=str(payment.pk)).count() == 1
