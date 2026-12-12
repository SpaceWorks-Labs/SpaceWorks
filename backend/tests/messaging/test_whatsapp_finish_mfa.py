"""MEMBER-FINISH-A (decisions 1208, 1220): the WhatsApp Meta webhook closed, and the template-list POST live and closed.

The Meta webhook is provider-authenticated, so "closed" is every way a callback can fail to authenticate for its URL:
the wrong generation, the wrong phone-number id, the wrong body signature, no signature, or another space's URL. Each is
exactly 403 `invalid_webhook` and leaves no receipt; the signed, correctly addressed callback is the home control (200).

The template-list POST goes through `save_binding`, which is the retired legacy writer (decision 1129(c)): with the
notification reconciliation complete it is 410 `legacy_messaging_retired`, while it is still
reconciling it is 503 `notification_cutover_closed`; either way no binding is written. An archived space is closed to its own manager.
"""
import hashlib
import hmac
import json

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.integrations.models import WhatsAppTemplateBinding
from apps.integrations.models_cutover import NotificationIngress
from apps.integrations.notification_cutover import state
from apps.makerspaces.models import Makerspace
from tests.messaging.canonical_helpers import whatsapp_channel
from tests.messaging.test_templates_m1h import binding, own_meta

pytestmark = pytest.mark.django_db
SECRET = "own-secret"


def _channel(space, manager):
    return whatsapp_channel(space, manager, credentials=own_meta("456") | {"app_secret": SECRET})


def _document():
    return {"object": "whatsapp_business_account", "entry": [{"id": "456", "changes": [{"field": "messages", "value": {
        "messaging_product": "whatsapp", "metadata": {"phone_number_id": "321"},
        "statuses": [{"id": "wamid.mfa", "status": "sent", "recipient_id": "14155552671"}]}}]}]}


def _post(client, space_id, generation, phone="321", *, secret=SECRET, signed=True):
    raw = json.dumps(_document()).encode()
    extra = {}
    if signed:
        extra["HTTP_X_HUB_SIGNATURE_256"] = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    url = reverse("whatsapp-meta-webhook", kwargs={"makerspace_id": space_id, "generation": generation,
                                                   "phone_number_id": phone})
    return client.post(url, raw, content_type="application/json", **extra)


def test_the_meta_webhook_refuses_every_callback_that_does_not_authenticate_for_its_url_and_stores_nothing(space, manager, client):
    config = _channel(space, manager)
    other = Makerspace.objects.create(name="Other lab", slug="other-lab")
    refusals = {
        "wrong generation": _post(client, space.pk, config.generation + 1),
        "wrong phone number id": _post(client, space.pk, config.generation, phone="999"),
        "wrong signature": _post(client, space.pk, config.generation, secret="wrong"),
        "no signature": _post(client, space.pk, config.generation, signed=False),
        "another space's url": _post(client, other.pk, config.generation),
    }
    for name, response in refusals.items():
        assert (response.status_code, response.data["code"]) == (403, "invalid_webhook"), name
    assert not NotificationIngress.objects.exists()
    home = _post(client, space.pk, config.generation)
    assert (home.status_code, home.data) == (200, {"accepted": True})
    assert NotificationIngress.objects.filter(channel="whatsapp").count() == 1


def test_the_meta_handshake_refuses_a_wrong_verify_token_and_a_wrong_mode_with_the_same_403(space, manager, client):
    config = _channel(space, manager)
    url = reverse("whatsapp-meta-webhook", kwargs={"makerspace_id": space.pk, "generation": config.generation,
                                                   "phone_number_id": "321"})
    good = client.get(url, {"hub.mode": "subscribe", "hub.verify_token": "own-verify", "hub.challenge": "ping"})
    assert (good.status_code, good.content) == (200, b"ping")
    for query in ({"hub.mode": "subscribe", "hub.verify_token": "nope", "hub.challenge": "ping"},
                  {"hub.mode": "unsubscribe", "hub.verify_token": "own-verify", "hub.challenge": "ping"}):
        refused = client.get(url, query)
        assert (refused.status_code, refused.data["code"]) == (403, "invalid_webhook")


def test_the_template_list_post_is_the_retired_writer_410_when_reconciled_and_503_while_reconciling_and_writes_nothing(space, manager, client):
    client.force_authenticate(manager)
    url = reverse("whatsapp-template-list", kwargs={"makerspace_id": space.pk})
    body = dict(binding(is_active=True))
    cutover = state()
    cutover.reconciled_at = timezone.now()
    cutover.save(update_fields=["reconciled_at"])
    reconciled = client.post(url, body, format="json")
    assert (reconciled.status_code, reconciled.data["code"]) == (410, "legacy_messaging_retired")
    cutover.reconciled_at = None
    cutover.save(update_fields=["reconciled_at"])
    reconciling = client.post(url, body, format="json")
    assert (reconciling.status_code, reconciling.data["code"]) == (503, "notification_cutover_closed")
    assert not WhatsAppTemplateBinding.objects.exists()


def test_the_template_list_post_refuses_an_invalid_body_400_before_the_writer_and_a_member_with_404(space, manager, member, client):
    url = reverse("whatsapp-template-list", kwargs={"makerspace_id": space.pk})
    client.force_authenticate(manager)
    invalid = client.post(url, {**binding(), "language": "en-AU"}, format="json")
    assert (invalid.status_code, set(invalid.data)) == (400, {"language"})
    client.force_authenticate(member)
    refused = client.post(url, binding(), format="json")
    missing = client.post(reverse("whatsapp-template-list", kwargs={"makerspace_id": space.pk + 9999}), binding(), format="json")
    assert refused.status_code == missing.status_code == 404
    assert not WhatsAppTemplateBinding.objects.exists()


def test_the_template_list_post_on_an_archived_space_is_closed_to_its_own_manager_exactly_404(space, manager, client):
    client.force_authenticate(manager)
    Makerspace.objects.filter(pk=space.pk).update(archived_at=timezone.now())
    url = reverse("whatsapp-template-list", kwargs={"makerspace_id": space.pk})
    closed = client.post(url, binding(), format="json")
    unknown = client.post(reverse("whatsapp-template-list", kwargs={"makerspace_id": space.pk + 9999}), binding(), format="json")
    assert closed.status_code == unknown.status_code == 404
    assert not WhatsAppTemplateBinding.objects.exists()
