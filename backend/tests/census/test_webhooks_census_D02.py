"""Signed ingress redelivery must preserve ledger, suppression, audit and outboxes."""
import hashlib
import hmac
import json
import time

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.integrations.models_timing import NotificationTimingPolicy
from apps.integrations.models_tracking import EmailProviderEvent
from apps.integrations.models_suppression import EmailSuppression
from apps.integrations.models_endpoints import ChannelConfiguration, NotificationEndpoint, NotificationEndpointChallenge
from apps.integrations.notification_proofs import digest
from apps.payments.models import ProcessedStripeEvent
from tests.census.defects_census_D02 import replay_assertion
from tests.census.effects_census_D02 import effects, unchanged
from tests.census.fixtures_census_D02 import no_network, seed_context
from tests.census.settlement_world_census_D02 import settlement_world
from tests.payments.test_native_webhooks_m1c import deliver
from tests.return_helpers import make_space

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_webhook, pytest.mark.area_payments,
              pytest.mark.area_notifications]
CASES = {
    "apps.payments.views.StripeWebhookView:POST": ("completed", "async_success"),
    "apps.payments.views.RazorpayWebhookView:POST": ("order.paid", "payment.captured"),
    "apps.integrations.views_bounce.BounceWebhookView:POST": ("bounce", "complaint"),
    "apps.integrations.views.TelegramWebhookView:POST": ("callback_query", "private_start", "technician_start"),
}


# The world is built per test on committed rows: a world built inside one long transaction keeps its
# source-gate advisory locks (apps/tenant_migration/gate_locks.py) until the module ends, and the census
# dispatch guard (conftest.py) refuses every request made under them.
@pytest.fixture
def webhook_world():
    with seed_context(transactional=True):
        space, actor, payment = settlement_world("census-d02-stripe")
        razorpay = settlement_world("census-d02-razorpay", vendor="razorpay")
        bounce_space = make_space("census-d02-bounce")
        policy = NotificationTimingPolicy(makerspace=bounce_space)
        policy.set_bounce_secret("d02-bounce-signing-secret")
        policy.save()
        telegram = ChannelConfiguration.objects.create(makerspace=space, channel="telegram", provider="telegram",
            enabled=True, personal_enabled=True, integration_identity="census-d02-telegram-installation")
        telegram.set_credentials({"bot_token": "12345:d02-test-token"})
        telegram.save(update_fields=["credentials"])
        yield space, payment, razorpay[2], bounce_space, telegram, actor


@pytest.mark.parametrize("event_type", ["completed", "async_success"])
def test_stripe_redelivery_is_an_exact_noop_after_one_real_settlement(webhook_world, event_type):
    space, payment, *_ = webhook_world
    kind = "checkout.session.completed" if event_type == "completed" else "checkout.session.async_payment_succeeded"
    event_id = "evt_census_d02_" + event_type
    raw = json.dumps({"id": event_id, "object": "event", "type": kind, "data": {"object": {
        "id": "cs_census_d02", "object": "checkout.session", "payment_status": "paid", "payment_intent": "pi_census_d02",
        "amount_total": 500, "currency": "usd"}}}).encode()
    stamp = int(time.time())
    signature = hmac.new(b"whsec_test_secret", str(stamp).encode() + b"." + raw, hashlib.sha256).hexdigest()
    browser, url = APIClient(), reverse("stripe-webhook", args=[space.public_code])
    headers = {"HTTP_STRIPE_SIGNATURE": f"t={stamp},v1={signature}"}
    audits = AuditLog.objects.filter(action="payment.paid_online", target_id=str(payment.pk)).count()
    first = browser.post(url, raw, content_type="application/json", **headers)
    assert (first.status_code, first.data) == (200, {"detail": "Verified."})
    payment.refresh_from_db()
    assert (payment.status, payment.stripe_payment_intent_id) == ("paid_online", "pi_census_d02")
    assert ProcessedStripeEvent.objects.filter(makerspace=space, stripe_event_id=event_id).count() == 1
    assert AuditLog.objects.filter(action="payment.paid_online", target_id=str(payment.pk)).count() == audits + 1
    before = effects()
    replay = browser.post(url, raw, content_type="application/json", **headers)
    assert (replay.status_code, replay.data) == (200, first.data)
    unchanged(before)


@pytest.mark.parametrize("event_type", ["completed", "async_success"])
def test_stripe_signed_missing_object_is_a_typed_no_write_refusal(webhook_world, event_type):
    # Keep the exact r2 payload that caused both captured 500s. Valid settlement
    # above now uses a provider-shaped envelope; this malformed case stays strict.
    space, payment, *_ = webhook_world
    kind = "checkout.session.completed" if event_type == "completed" else "checkout.session.async_payment_succeeded"
    raw = json.dumps({"id": "evt_census_d02_" + event_type, "type": kind, "data": {"object": {
        "id": "cs_census_d02", "payment_status": "paid", "payment_intent": "pi_census_d02",
        "amount_total": 500, "currency": "usd"}}}).encode()
    stamp = int(time.time())
    signature = hmac.new(b"whsec_test_secret", str(stamp).encode() + b"." + raw, hashlib.sha256).hexdigest()
    browser, url = APIClient(), reverse("stripe-webhook", args=[space.public_code])
    browser.raise_request_exception = False  # Inspect the real captured HTTP 500.
    before = effects()
    response = browser.post(url, raw, content_type="application/json", HTTP_STRIPE_SIGNATURE=f"t={stamp},v1={signature}")
    with replay_assertion():
        # The concurrently landed payload fix in payments/views.py:60-64
        # documents this exact status/code and retains the existing detail.
        assert (response.status_code, getattr(response, "data", None)) == (
            400, {"detail": "Invalid Stripe webhook signature.", "code": "invalid_payload"})
        unchanged(before)
        payment.refresh_from_db()
        assert payment.status == "pending"


@pytest.mark.parametrize("event_type", ["order.paid", "payment.captured"])
def test_razorpay_redelivery_is_an_exact_noop_after_one_real_settlement(webhook_world, event_type):
    payment = webhook_world[2]
    # The module fixture's ORM object may have been refreshed in an earlier
    # parameter, while pytest rolled back its rows. Always refresh before use.
    payment.refresh_from_db()
    browser, event_id = APIClient(), "evt_d02_razorpay_" + event_type
    audits = AuditLog.objects.filter(action="payment.paid_online", target_id=str(payment.pk)).count()
    first = deliver(browser, payment, event_type, event_id)
    assert (first.status_code, first.data) == (200, {"detail": "Verified."})
    payment.refresh_from_db()
    assert (payment.status, payment.external_payment_id) == ("paid_online", "pay_m1c")
    assert ProcessedStripeEvent.objects.filter(makerspace=payment.makerspace, stripe_event_id=event_id).count() == 1
    assert AuditLog.objects.filter(action="payment.paid_online", target_id=str(payment.pk)).count() == audits + 1
    before = effects()
    replay = deliver(browser, payment, event_type, event_id)
    assert (replay.status_code, replay.data) == (200, first.data)
    unchanged(before)


@pytest.mark.parametrize("reason", ["bounce", "complaint"])
def test_email_provider_event_redelivery_does_not_duplicate_suppression_or_audit(webhook_world, reason):
    space, key = webhook_world[3], "d02-provider-" + reason
    raw = json.dumps({"event_id": key, "address": "d02@example.test", "reason": reason}).encode()
    stamp = str(int(time.time()))
    signature = hmac.new(b"d02-bounce-signing-secret", stamp.encode() + b"." + raw, hashlib.sha256).hexdigest()
    headers = {"HTTP_X_SPACEWORKS_TIMESTAMP": stamp, "HTTP_X_SPACEWORKS_SIGNATURE": signature}
    browser, url = APIClient(), reverse("email-bounce-webhook", args=[space.pk])
    audits = AuditLog.objects.count()
    first = browser.post(url, raw, content_type="application/json", **headers)
    assert (first.status_code, first.data) == (200, {"accepted": True})
    assert EmailProviderEvent.objects.filter(makerspace=space, event_id=key).count() == 1
    assert EmailSuppression.objects.filter(makerspace=space, reason=reason).count() == 1
    assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[audits:]) == [
        "email.provider_event_received", "email.suppressed_provider"]
    before = effects()
    replay = browser.post(url, raw, content_type="application/json", **headers)
    assert (replay.status_code, replay.data) == (200, first.data)
    unchanged(before)


def test_telegram_callback_redelivery_remains_inert(settings):
    settings.TELEGRAM_WEBHOOK_SECRET = "d02-telegram-secret"
    browser = APIClient()
    url = reverse("telegram-webhook")
    body = {"update_id": 57302, "callback_query": {"id": "d02-callback", "data": "accept:1"}}
    before = effects()
    for _ in range(2):
        response = browser.post(url, body, format="json", HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN="d02-telegram-secret")
        assert (response.status_code, response.data) == (200, {"detail": "Ignored."})
        unchanged(before)


def test_telegram_private_start_redelivery_links_the_account_exactly_once(webhook_world, settings):
    from datetime import timedelta
    from django.utils import timezone

    settings.TELEGRAM_WEBHOOK_SECRET = "d02-telegram-secret"
    space, _, _, _, config, actor = webhook_world
    now, code = timezone.now(), "d02_private_start_proof"
    challenge = NotificationEndpointChallenge.objects.create(makerspace=space, user=actor, configuration=config,
        integration_generation=config.generation, integration_identity=config.integration_identity,
        code_digest=digest(code), expires_at=now + timedelta(minutes=10), consented_at=now, consent_version="v1")
    body = {"update_id": 57303, "message": {"text": "/start " + code,
        "chat": {"id": 789, "type": "private"}, "from": {"id": 789, "is_bot": False}}}
    browser, url = APIClient(), reverse("telegram-webhook")
    audits = AuditLog.objects.filter(action="notification.endpoint_verified").count()
    first = browser.post(url, body, format="json", HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN="d02-telegram-secret")
    assert (first.status_code, first.data) == (200, {"detail": "Ignored."})
    assert NotificationEndpoint.objects.filter(configuration=config, user=actor).count() == 1
    assert AuditLog.objects.filter(action="notification.endpoint_verified").count() == audits + 1
    challenge.refresh_from_db()
    assert (challenge.attempts, challenge.endpoint_id) == (1, NotificationEndpoint.objects.get(configuration=config).pk)
    assert challenge.consumed_at is not None
    before = effects()
    replay = browser.post(url, body, format="json", HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN="d02-telegram-secret")
    assert (replay.status_code, replay.data) == (200, first.data)
    unchanged(before)


@pytest.mark.parametrize("proof_kind", ["technician_start"])
def test_telegram_technician_start_redelivery_is_an_exact_noop(webhook_world, settings, proof_kind):
    from datetime import timedelta
    from django.utils import timezone
    from apps.maintenance.models import TechnicianContact
    from apps.maintenance.repairs.optin import digest as technician_digest

    settings.TELEGRAM_WEBHOOK_SECRET = "d02-telegram-secret"
    code = "d02_technician_start_proof"
    space = webhook_world[0]
    contact = TechnicianContact.objects.create(makerspace=space, kind="external", name="D02 Technician", email="tech@example.test",
        opt_in_digest=technician_digest(code), opt_in_expires_at=timezone.now() + timedelta(days=1))
    body = {"update_id": 57304, "message": {"text": "/start " + code,
        "chat": {"id": 789, "type": "private"}, "from": {"id": 789, "is_bot": False}}}
    browser, url = APIClient(), reverse("telegram-webhook")
    audits = AuditLog.objects.filter(action="technician.opted_in").count()
    first = browser.post(url, body, format="json", HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN="d02-telegram-secret")
    assert (first.status_code, first.data) == (200, {"detail": "Ignored."})
    contact.refresh_from_db()
    assert contact.telegram_chat_id == "789"
    assert AuditLog.objects.filter(action="technician.opted_in").count() == audits + 1
    before = effects()
    replay = browser.post(url, body, format="json", HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN="d02-telegram-secret")
    assert (replay.status_code, replay.data) == (200, first.data)
    unchanged(before)

    other_chat = {**body, "update_id": 57305, "message": {**body["message"],
        "chat": {"id": 790, "type": "private"}, "from": {"id": 790, "is_bot": False}}}
    refused = browser.post(url, other_chat, format="json", HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN="d02-telegram-secret")
    assert (refused.status_code, refused.data) == (200, first.data)
    unchanged(before)


@pytest.mark.parametrize("legacy", [True, False], ids=["legacy-link", "consumed-link"])
def test_delayed_technician_start_does_not_restore_withdrawn_consent(webhook_world, settings, legacy):
    from datetime import timedelta

    from django.utils import timezone

    from apps.maintenance.models import TechnicianContact
    from apps.maintenance.repairs import optin, services_contacts
    from tests.return_helpers import make_member

    settings.TELEGRAM_WEBHOOK_SECRET = "d02-telegram-secret"
    space = webhook_world[0]
    manager = make_member("d02-technician-privacy-manager", space)
    code, now = "d02_delayed_technician_proof", timezone.now()
    digest_value = hashlib.sha256(code.encode()).hexdigest() if legacy else optin.digest(code)
    setup = {"telegram_chat_id": "789", "telegram_opted_in_at": now, "channels": ["email", "telegram"]} if legacy else {}
    contact = TechnicianContact.objects.create(makerspace=space, kind="external", name="D02 Technician",
        opt_in_digest=digest_value, opt_in_expires_at=now + timedelta(days=1), **setup)
    body = {"update_id": 57306, "message": {"text": "/start " + code,
        "chat": {"id": 789, "type": "private"}, "from": {"id": 789, "is_bot": False}}}
    browser, url = APIClient(), reverse("telegram-webhook")

    def deliver_start():
        return browser.post(url, body, format="json", HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN="d02-telegram-secret")

    if not legacy:
        first = deliver_start()
        assert (first.status_code, first.data) == (200, {"detail": "Ignored."})
        contact.refresh_from_db()
        assert contact.telegram_chat_id == "789" and contact.telegram_opted_in_at is not None
        assert contact.opt_in_digest != digest_value
    withdrawn = services_contacts.withdraw_consent(manager, contact, "telegram")
    assert (withdrawn.telegram_chat_id, withdrawn.telegram_opted_in_at) == ("", None)
    assert optin.contact_for_token(code).pk == contact.pk
    before = effects()
    retry = deliver_start()
    assert (retry.status_code, retry.data) == (200, {"detail": "Ignored."})
    contact.refresh_from_db()
    assert (contact.telegram_chat_id, contact.telegram_opted_in_at, contact.opt_in_digest) == (
        "", None, withdrawn.opt_in_digest)
    unchanged(before)


def test_unused_legacy_technician_link_omits_telegram_command_but_accepts_web_consent(webhook_world):
    from datetime import timedelta

    from django.utils import timezone

    from apps.maintenance.models import TechnicianContact

    space = webhook_world[0]
    code = "d02_unused_legacy_technician_link"
    contact = TechnicianContact.objects.create(makerspace=space, kind="external", name="D02 Technician",
        phone="+12025550102", opt_in_digest=hashlib.sha256(code.encode()).hexdigest(),
        opt_in_expires_at=timezone.now() + timedelta(days=1))
    browser, url = APIClient(), reverse("public-technician-opt-in", args=[code])
    expected = {"makerspace_name": space.name, "technician_name": contact.name,
        "has_phone": True, "telegram_start": None,
        "consent": {"email": True, "telegram": False, "whatsapp": False, "sms": False}}
    before = effects()
    page = browser.get(url)
    assert (page.status_code, page.data) == (200, expected)
    unchanged(before)

    accepted = browser.post(url, {"channels": ["sms"]}, format="json")
    assert (accepted.status_code, accepted.data) == (200, {**expected, "consent": {**expected["consent"], "sms": True}})
    contact.refresh_from_db()
    assert contact.sms_opted_in_at is not None and contact.telegram_opted_in_at is None
    audit = AuditLog.objects.get(action="technician.opted_in", makerspace=space, target_id=str(contact.pk))
    assert audit.meta == {"contact_id": contact.pk, "channels": ["sms"]}


def test_legacy_link_reports_existing_telegram_consent_with_a_nullable_command(webhook_world):
    from datetime import timedelta

    from django.utils import timezone

    from apps.maintenance.models import TechnicianContact
    from apps.maintenance.repairs.serializers_contacts import TechnicianOptInPageSerializer

    space = webhook_world[0]
    now = timezone.now()
    code = "d02_legacy_technician_already_consented"
    contact = TechnicianContact.objects.create(makerspace=space, kind="external", name="D02 Technician",
        opt_in_digest=hashlib.sha256(code.encode()).hexdigest(), opt_in_expires_at=now + timedelta(days=1),
        telegram_chat_id="789", telegram_opted_in_at=now, channels=["email", "telegram"])
    assert TechnicianOptInPageSerializer().fields["telegram_start"].allow_null is True
    before = effects()
    page = APIClient().get(reverse("public-technician-opt-in", args=[code]))
    assert (page.status_code, page.data.get("code"), page.data) == (200, None, {
        "makerspace_name": space.name, "technician_name": contact.name, "has_phone": False, "telegram_start": None,
        "consent": {"email": True, "telegram": True, "whatsapp": False, "sms": False},
    })
    unchanged(before)
