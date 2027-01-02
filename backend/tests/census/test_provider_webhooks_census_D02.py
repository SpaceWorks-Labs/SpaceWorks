"""Round 7: authenticated provider redelivery for the six webhooks without a proof.

Each promise is the provider event identity read from the handler:
- native email callback (mail_providers/webhooks.py:25-33): one
  EmailProviderWebhookReceipt per (space, provider, event id); a redelivery returns early.
- WhatsApp Meta/Twilio (notification_ingress.py:21-47): one NotificationIngress per
  dedupe key (provider message identity); audit only when created.
- managed-hosting Stripe/Razorpay (managed_hosting/online.py:125-144): settle only
  an OPEN invoice; a redelivery finds it paid and writes nothing.
- Stripe Connect (payments services apply_connect_webhook_event): ProcessedStripeEvent
  per event id; the account state applies once.
Every redelivery is the same signed bytes; the response is identical and no row,
money, audit or outbound callback changes.
"""
import base64
import hashlib
import hmac
import json
import time

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from tests.census.effects_census_D02 import effects, unchanged
from tests.census.fixtures_census_D02 import no_network  # noqa: F401

pytestmark = [pytest.mark.django_db, pytest.mark.area_webhook, pytest.mark.area_notifications,
              pytest.mark.area_payments]
CASES = {
    "apps.integrations.views_bounce.ProviderBounceWebhookView:POST": ("resend",),
    "apps.integrations.notification_wa_meta_views.MetaWebhookView:POST": ("stop",),
    "apps.integrations.notification_wa_twilio_views.TwilioWhatsAppWebhookView:POST": ("inbound",),
    "apps.managed_hosting.views_space.StripeHostingCallbackView:POST": ("stripe",),
    "apps.managed_hosting.views_space.RazorpayHostingCallbackView:POST": ("razorpay",),
    "apps.payments_rail.views_connect.StripeConnectWebhookView:POST": ("deauthorized",),
}


def _redelivered(send, expected_status, expected_body, observe):
    first = send()
    assert (first.status_code, _body(first)) == (expected_status, expected_body), _body(first)
    observed = observe()
    before = effects()
    replay = send()
    assert (replay.status_code, _body(replay)) == (first.status_code, _body(first))
    assert observe() == observed
    unchanged(before)
    return observed


def _body(response):
    return getattr(response, "data", None) if hasattr(response, "data") else response.content


def test_native_email_provider_redelivery_records_one_receipt_and_one_suppression(settings):
    from rest_framework.test import APIRequestFactory
    from apps.integrations.email_preferences import address_hash
    from apps.integrations.models_email import EmailLog, EmailProviderWebhookReceipt
    from apps.integrations.models_suppression import EmailSuppression
    from apps.integrations.models_tracking import EmailProviderEvent
    from apps.integrations.views_bounce import ProviderBounceWebhookView
    from tests.return_helpers import make_space
    settings.EMAIL_PROVIDER_WEBHOOKS_ENABLED = True
    key = b"0123456789abcdef0123456789abcdef"
    space = make_space("d02-native-mail")
    space.email_provider = "resend"
    space.set_email_provider_config({"api_key": "re_d02_test", "webhook_secret": "whsec_" + base64.b64encode(key).decode()})
    space.save(update_fields=["email_provider", "email_provider_config"])
    log = EmailLog.objects.create(makerspace=space, to_email="member@example.test", subject="Notice", status="sent",
        provider_name="resend", provider_message_id="d02-opaque", provider_recipient_hash=address_hash(space.pk, "member@example.test"))
    raw = json.dumps({"type": "email.bounced", "data": {"email_id": "d02-opaque"}}).encode()
    stamp = str(int(time.time()))
    signature = base64.b64encode(hmac.new(key, b"d02-svix." + stamp.encode() + b"." + raw, hashlib.sha256).digest()).decode()

    def send():
        request = APIRequestFactory().post("/callback", raw, content_type="application/json",
            HTTP_SVIX_ID="d02-svix", HTTP_SVIX_TIMESTAMP=stamp, HTTP_SVIX_SIGNATURE="v1," + signature)
        return ProviderBounceWebhookView.as_view()(request, makerspace_id=space.pk, provider="resend")

    observe = lambda: (EmailProviderWebhookReceipt.objects.filter(log=log).count(),  # noqa: E731
                       EmailProviderEvent.objects.filter(makerspace=space).count(),
                       list(EmailSuppression.objects.filter(makerspace=space).values_list("reason", flat=True)),
                       EmailLog.objects.values_list("provider_delivery_status", flat=True).get(pk=log.pk))
    assert _redelivered(send, 200, {"accepted": True}, observe) == (1, 1, ["bounce"], "bounce")


def _cutover():
    from apps.integrations.models_cutover import NotificationCutover
    NotificationCutover.objects.update_or_create(pk=1, defaults={"route": "receipt_only", "sending_enabled": False,
        "barrier_at": None, "copied_at": None, "reconciled_at": None, "activated_at": None, "snapshot": {}})


def _ingress(space):
    from apps.integrations.models_cutover import NotificationIngress
    from apps.integrations.models_messaging_consent import MessagingSuppression
    return lambda: (NotificationIngress.objects.filter(makerspace=space).count(),  # noqa: E731
                    MessagingSuppression.objects.filter(channel="whatsapp", lifted_at=None).count())


def test_whatsapp_meta_stop_redelivery_keeps_one_ingress_receipt():
    from apps.integrations.models_endpoints import ChannelConfiguration
    from tests.return_helpers import make_space
    _cutover()
    space = make_space("d02-wa-meta")
    config = ChannelConfiguration(makerspace=space, channel="whatsapp", provider="meta", generation=2,
        integration_identity="345", sender_key="meta:234:345", enabled=False, personal_enabled=False)
    config.set_credentials({"app_id": "123", "business_account_id": "234", "phone_number_id": "345",
        "access_token": "access-token", "app_secret": "app-secret", "webhook_verify_token": "verify-token"})
    config.save()
    body = json.dumps({"object": "whatsapp_business_account", "entry": [{"id": "234", "changes": [{
        "field": "messages", "value": {"messaging_product": "whatsapp", "metadata": {"phone_number_id": "345"},
            "messages": [{"id": "wamid.d02-stop", "from_user_id": "opaque-d02", "type": "text",
                          "text": {"body": "STOP"}}]}}]}]}).encode()
    signature = "sha256=" + hmac.new(b"app-secret", body, hashlib.sha256).hexdigest()
    url = reverse("whatsapp-meta-webhook", kwargs={"makerspace_id": space.pk, "generation": 2, "phone_number_id": "345"})
    send = lambda: APIClient().post(url, body, content_type="application/json", HTTP_X_HUB_SIGNATURE_256=signature)  # noqa: E731
    assert _redelivered(send, 200, {"accepted": True}, _ingress(space)) == (1, 1)


@pytest.mark.parametrize("kind", ["inbound", "status"])
def test_whatsapp_twilio_redelivery_keeps_one_ingress_receipt(kind):
    from urllib.parse import urlencode
    from apps.integrations.models_endpoints import ChannelConfiguration
    from tests.return_helpers import make_space
    _cutover()
    space = make_space("d02-wa-twilio-" + kind)
    config = ChannelConfiguration(makerspace=space, channel="whatsapp", provider="twilio", generation=2,
        integration_identity="installation", enabled=False, personal_enabled=False)
    config.set_credentials({"account_sid": "AC" + "a" * 32, "auth_token": "b" * 32,
        "whatsapp_sender": "+14155550100", "public_base_url": "https://api.example.test"})
    config.save()
    business, member = "whatsapp:+14155550100", "whatsapp:+14155550123"
    if kind == "inbound":
        path = reverse("whatsapp-twilio-inbound", kwargs={"makerspace_id": space.pk, "generation": 2})
        params = {"From": member, "To": business, "OptOutType": "STOP", "Body": "unsubscribe"}
    else:
        # Authentication survives a deleted delivery (notification_wa_twilio_callbacks.py:96-97).
        path = reverse("whatsapp-twilio-status", kwargs={"makerspace_id": space.pk, "generation": 2,
                                                         "delivery_id": 9})
        params = {"From": business, "To": member, "MessageStatus": "delivered"}
    params.update(AccountSid="AC" + "a" * 32, MessageSid="SM" + "2" * 32)
    material = "https://api.example.test" + path + "".join(k + params[k] for k in sorted(params))
    signature = base64.b64encode(hmac.new(b"b" * 32, material.encode(), hashlib.sha1).digest()).decode()
    send = lambda: APIClient().post(path, urlencode(params), content_type="application/x-www-form-urlencoded",  # noqa: E731
                                    HTTP_X_TWILIO_SIGNATURE=signature)
    assert _redelivered(send, 200, b"<Response/>", _ingress(space)) == (1, 1 if kind == "inbound" else 0)


def _hosting(settings, provider):
    from datetime import date
    from apps.managed_hosting import billing
    from apps.managed_hosting.models import PlatformHostingBillingSettings
    from tests.r2_superadmin_local.helpers import space, superadmin
    settings.MANAGED_PLANS_ENABLED, settings.MANAGED_BILLING_ONLINE_ENABLED = True, True
    lab = space("d02-hosting-" + provider)
    row = billing.create_invoice(superadmin("d02-hosting-root"), {"makerspace_id": lab.pk, "amount_minor": 5000,
        "currency": "usd", "description": "Hosting", "due_on": date.today()})
    platform = PlatformHostingBillingSettings.load()
    platform.provider = provider
    platform.set_secret(f"{provider}_webhook_secret", f"d02_{provider}_secret")
    platform.save()
    return row


def _settled(row):
    from apps.managed_hosting.models import HostingInvoice
    invoice = HostingInvoice.objects.get(pk=row.pk)
    return invoice.status, list(invoice.receipts.values_list("reference", "amount_minor"))


@pytest.mark.django_db(transaction=True)
def test_managed_hosting_stripe_redelivery_settles_the_invoice_once(settings):
    row = _hosting(settings, "stripe")
    raw = json.dumps({"id": "evt_d02_hosting", "object": "event", "type": "checkout.session.completed",
        "data": {"object": {"id": "cs_d02", "object": "checkout.session", "payment_status": "paid",
                            "metadata": {"hosting_invoice_id": str(row.pk)}, "amount_total": 5000,
                            "currency": "usd", "payment_intent": "pi_d02_hosting"}}}).encode()
    stamp = int(time.time())
    signature = hmac.new(b"d02_stripe_secret", str(stamp).encode() + b"." + raw, hashlib.sha256).hexdigest()
    # The verified event must parse before the view's catch-all maps any error to 400
    # "Invalid signature." (managed_hosting/views_space.py:76-79): assert it directly.
    from apps.managed_hosting import online
    assert online.verify_stripe(raw, f"t={stamp},v1={signature}") == {
        "invoice_id": str(row.pk), "amount_minor": 5000, "currency": "USD", "reference": "pi_d02_hosting",
        "method": "online_stripe"}
    send = lambda: APIClient().post(reverse("managed-hosting-stripe-webhook"), raw,  # noqa: E731
        content_type="application/json", HTTP_STRIPE_SIGNATURE=f"t={stamp},v1={signature}")
    assert _redelivered(send, 200, {"received": True}, lambda: _settled(row)) == (
        "paid", [("pi_d02_hosting", 5000)])


@pytest.mark.django_db(transaction=True)
def test_managed_hosting_razorpay_redelivery_settles_the_invoice_once(settings):
    row = _hosting(settings, "razorpay")
    raw = json.dumps({"event": "payment_link.paid", "payload": {
        "payment_link": {"entity": {"id": "plink_d02", "notes": {"hosting_invoice_id": str(row.pk)}}},
        "payment": {"entity": {"id": "pay_d02_hosting", "amount": 5000, "currency": "USD"}}}}).encode()
    signature = hmac.new(b"d02_razorpay_secret", raw, hashlib.sha256).hexdigest()
    send = lambda: APIClient().post(reverse("managed-hosting-razorpay-webhook"), raw,  # noqa: E731
        content_type="application/json", HTTP_X_RAZORPAY_SIGNATURE=signature)
    assert _redelivered(send, 200, {"received": True}, lambda: _settled(row)) == (
        "paid", [("pay_d02_hosting", 5000)])


def test_stripe_connect_deauthorization_redelivery_applies_once():
    from apps.payments.models import MakerspacePaymentSettings, PlatformStripeConnectSettings, ProcessedStripeEvent
    from tests.return_helpers import make_space
    platform = PlatformStripeConnectSettings.load()
    platform.set_stripe_secret_key("sk_platform")
    platform.set_stripe_webhook_secret("whsec_d02_platform")
    platform.stripe_connect_client_id = "ca_platform"
    platform.save()
    merchant = MakerspacePaymentSettings.objects.create(makerspace=make_space("d02-connect"),
        connect_account_id="acct_d02connect", connect_status=MakerspacePaymentSettings.ConnectStatus.ACTIVE,
        connect_charges_enabled=True, connect_payouts_enabled=True)
    raw = json.dumps({"id": "evt_d02_deauth", "object": "event", "created": int(time.time()) + 1,
        "account": "acct_d02connect", "type": "account.application.deauthorized",
        "data": {"object": {"id": "acct_d02connect", "object": "application"}}}).encode()
    stamp = int(time.time())
    signature = hmac.new(b"whsec_d02_platform", str(stamp).encode() + b"." + raw, hashlib.sha256).hexdigest()
    send = lambda: APIClient().post(reverse("stripe-connect-webhook"), raw, content_type="application/json",  # noqa: E731
                                    HTTP_STRIPE_SIGNATURE=f"t={stamp},v1={signature}")

    def observe():
        row = MakerspacePaymentSettings.objects.get(pk=merchant.pk)
        return (row.connect_status, row.connect_charges_enabled, row.connect_payouts_enabled,
                ProcessedStripeEvent.objects.filter(makerspace=row.makerspace, stripe_event_id="evt_d02_deauth").count())
    assert _redelivered(send, 200, {"detail": "Verified."}, observe) == (
        MakerspacePaymentSettings.ConnectStatus.DISCONNECTED, False, False, 1)
