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
