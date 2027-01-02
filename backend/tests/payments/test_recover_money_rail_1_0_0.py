"""RECOVER-MONEY (decision 1217): provider webhooks (test mode, mocked verification) and foreign payments.

A webhook has no role, only a signature, so its tenancy question is: can an event verified for space A settle a charge
of space B? Each test settles the HOME charge through the same route first (a non-404 control), then proves the foreign
charge is untouched and acknowledged exactly as an unknown charge is.
"""
import json
from decimal import Decimal
from unittest.mock import Mock

import pytest
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.payments.models import MakerspacePaymentSettings, Payment, PlatformStripeConnectSettings
from tests.payments.account_helpers import make_payer
from tests.payments.test_archived_space_payments import _membership_payment, _stripe_signature
from tests.payments.test_models import configured_settings
from tests.payments.test_razorpay_provider import configure_razorpay, paid_body, sign
from tests.return_helpers import make_member, make_space

pytestmark = pytest.mark.django_db


def _charge(slug, **fields):
    space = make_space(slug)
    member = make_member(f"{slug}-m", space, membership_role="custom", role="requester")
    return space, _membership_payment(space, member, **fields)


def test_razorpay_event_for_another_spaces_charge_changes_nothing():
    home, home_charge = _charge("rcm-rz-a", provider=Payment.Provider.RAZORPAY)
    other, other_charge = _charge("rcm-rz-b", provider=Payment.Provider.RAZORPAY)
    configure_razorpay(home)
    Payment.objects.filter(pk=home_charge.pk).update(external_order_id="plink_home")
    Payment.objects.filter(pk=other_charge.pk).update(external_order_id="plink_other")
    url = f"/api/v1/webhooks/razorpay/{home.public_code}"

    def post(link, payment, event_id):
        body = paid_body(link_id=link, payment_pk=payment.pk)
        return APIClient().generic("POST", url, body, content_type="application/json",
                                   HTTP_X_RAZORPAY_SIGNATURE=sign(body), HTTP_X_RAZORPAY_EVENT_ID=event_id)

    audits = AuditLog.objects.filter(makerspace=other).count()
    foreign = post("plink_other", other_charge, "evt_foreign")
    missing = post("plink_missing", home_charge, "evt_missing")
    assert foreign.status_code == missing.status_code == 200
    assert Payment.objects.get(pk=other_charge.pk).status == Payment.Status.PENDING
    assert Payment.objects.get(pk=home_charge.pk).status == Payment.Status.PENDING
    assert AuditLog.objects.filter(makerspace=other).count() == audits
    home_event = post("plink_home", home_charge, "evt_home")
    assert home_event.status_code == 200
    assert Payment.objects.get(pk=home_charge.pk).status == Payment.Status.PAID_ONLINE
    assert Payment.objects.get(pk=other_charge.pk).status == Payment.Status.PENDING


def test_razorpay_webhook_for_an_unknown_space_code_is_refused_and_a_bad_signature_changes_nothing():
    home, charge = _charge("rcm-rz-c", provider=Payment.Provider.RAZORPAY)
    configure_razorpay(home)
    Payment.objects.filter(pk=charge.pk).update(external_order_id="plink_c")
    body = paid_body(link_id="plink_c", payment_pk=charge.pk)
    headers = {"HTTP_X_RAZORPAY_SIGNATURE": sign(body), "HTTP_X_RAZORPAY_EVENT_ID": "evt_c"}
    unknown = APIClient().generic("POST", "/api/v1/webhooks/razorpay/nosuchcode", body,
                                  content_type="application/json", **headers)
    assert unknown.status_code == 400 and unknown.json() == {"detail": "Invalid Razorpay webhook signature."}
    forged = APIClient().generic("POST", f"/api/v1/webhooks/razorpay/{home.public_code}", body,
                                 content_type="application/json", HTTP_X_RAZORPAY_SIGNATURE="0" * 64,
                                 HTTP_X_RAZORPAY_EVENT_ID="evt_c2")
    assert (forged.status_code, forged.content) == (unknown.status_code, unknown.content)  # one generic answer
    assert Payment.objects.get(pk=charge.pk).status == Payment.Status.PENDING


def _stripe_event(event_id, session):
    return json.dumps({"id": event_id, "object": "event", "type": "checkout.session.completed", "data": {"object": {
        "id": session, "payment_status": "paid", "payment_intent": f"pi_{session}"}}}, separators=(",", ":")).encode()


def test_stripe_event_for_another_spaces_checkout_changes_nothing_and_the_home_one_settles():
    home, home_charge = _charge("rcm-st-a")
    other, other_charge = _charge("rcm-st-b")
    configured_settings(home)
    Payment.objects.filter(pk=home_charge.pk).update(stripe_checkout_session_id="cs_home")
    Payment.objects.filter(pk=other_charge.pk).update(stripe_checkout_session_id="cs_other")
    url = f"/api/v1/webhooks/stripe/{home.public_code}"

    def post(event_id, session):
        body = _stripe_event(event_id, session)
        return APIClient().generic("POST", url, body, content_type="application/json",
                                   HTTP_STRIPE_SIGNATURE=_stripe_signature(body))

    foreign, missing = post("evt_foreign", "cs_other"), post("evt_missing", "cs_missing")
    assert (foreign.status_code, foreign.content) == (missing.status_code, missing.content)
    assert Payment.objects.get(pk=other_charge.pk).status == Payment.Status.PENDING
    assert Payment.objects.get(pk=home_charge.pk).status == Payment.Status.PENDING
    assert post("evt_home", "cs_home").status_code == 200
    assert Payment.objects.get(pk=home_charge.pk).status == Payment.Status.PAID_ONLINE
    assert Payment.objects.get(pk=other_charge.pk).status == Payment.Status.PENDING


def test_connect_event_for_another_spaces_checkout_changes_nothing_and_the_home_one_settles(settings, monkeypatch):
    from apps.payments.services import create_payment
    from tests.payments.test_connect import service_request
    from tests.return_helpers import enable_online_rail

    settings.PLATFORM_DOMAIN_SUFFIX = ".managed.test"
    platform = PlatformStripeConnectSettings.load()
    platform.set_stripe_secret_key("sk_platform")
    platform.set_stripe_webhook_secret("whsec_platform")
    platform.stripe_connect_client_id = "ca_platform"
    platform.save()
    made = {}
    for tag in ("a", "b"):
        space = make_space(f"rcm-cn-{tag}")
        enable_online_rail(space, "machines")
        MakerspacePaymentSettings.objects.create(
            makerspace=space, connect_account_id=f"acct_{tag}",
            connect_status=MakerspacePaymentSettings.ConnectStatus.ACTIVE, connect_charges_enabled=True)
        actor = make_payer(f"rcm-cn-{tag}-p", space)
        charge = create_payment(makerspace=space, subject_type="machine_service_request",
                                subject_id=service_request(space, actor).id, member=actor, amount=Decimal("4.00"),
                                currency="usd", created_by=actor)
        Payment.objects.filter(pk=charge.pk).update(stripe_checkout_session_id=f"cs_{tag}")
        made[tag] = charge

    def post(account, session, event_id):
        event = {"id": event_id, "account": account, "type": "checkout.session.completed", "data": {"object": {
            "id": session, "payment_status": "paid", "payment_intent": f"pi_{session}"}}}
        monkeypatch.setattr("apps.payments_rail.views_connect.construct_event", Mock(return_value=event))
        return APIClient().generic("POST", "/api/v1/webhooks/stripe/connect", b"{}", content_type="application/json",
                                   HTTP_STRIPE_SIGNATURE="t=1,v1=valid", HTTP_HOST="localhost")

    foreign = post("acct_a", "cs_b", "evt_cross")
    missing = post("acct_a", "cs_none", "evt_none")
    assert (foreign.status_code, foreign.content) == (missing.status_code, missing.content)
    for charge in made.values():
        assert Payment.objects.get(pk=charge.pk).status == Payment.Status.PENDING
    assert post("acct_b", "cs_b", "evt_home").status_code == 200
    assert Payment.objects.get(pk=made["b"].pk).status == Payment.Status.PAID_ONLINE
    assert Payment.objects.get(pk=made["a"].pk).status == Payment.Status.PENDING
    # closed: a later event for the already-settled charge is acknowledged, applies nothing twice and writes no second receipt
    late = post("acct_b", "cs_b", "evt_late")
    assert late.status_code == 200
    assert Payment.objects.get(pk=made["b"].pk).status == Payment.Status.PAID_ONLINE
    assert AuditLog.objects.filter(action="payment.paid_online", target_id=str(made["b"].pk)).count() == 1
