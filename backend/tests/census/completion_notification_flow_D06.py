"""Real canonical delivery setup; preferences, resolution, claims and quotas run."""
import json
from uuid import uuid4

from django.utils import timezone
from django.utils.dateparse import parse_datetime

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.evidence.models import EvidencePhoto
from apps.hardware_requests.models import HardwareRequest, HardwareRequestItem
from apps.integrations.messaging.legacy_probe import WHATSAPP_PROBE_DEADLINE
from apps.integrations.models_contract import NotificationDelivery, NotificationEnvelope
from apps.integrations.models_cutover import NotificationCutover
from apps.integrations.models_endpoints import NotificationEndpoint
from apps.integrations.notification_delivery import ensure_deliveries
from apps.inventory.models import InventoryProduct
from apps.notifications.models_preferences import NotificationPreference
from apps.payments.models import Payment, Refund


def queue(space, user, config, endpoint, source):
    NotificationCutover.objects.update_or_create(pk=1, defaults={
        "route": "canonical", "sending_enabled": True, "activated_at": timezone.now()})
    NotificationPreference.objects.update_or_create(makerspace=space, user=user, category="hardware_requests",
        defaults={"channels": [config.channel], "email_fallback": False})
    endpoint.last_inbound_at = timezone.now()
    endpoint.save(update_fields=["last_inbound_at"])
    envelope = NotificationEnvelope.objects.create(makerspace=space, recipient=user, feature="hardware_requests",
        stream="hardware", event="accepted", audience="requester", source_kind=source,
        dedup_key="census-d06:" + uuid4().hex, context={"locale": "en"},
        message_body=json.dumps({"subject": "Loan", "text": "Your loan changed."}))
    # A real enqueue binds the verified endpoint once. Retries must not infer
    # a replacement from whichever endpoint happens to be current later.
    envelope.routing_snapshot = {config.channel: {"id": endpoint.pk,
        "generation": endpoint.integration_generation, "provider": endpoint.provider,
        "identity": endpoint.integration_identity}}
    envelope.save(update_fields=["routing_snapshot"])
    ensure_deliveries(envelope)
    return NotificationDelivery.objects.get(envelope=envelope, channel=config.channel)


def snapshot():
    models = (User, HardwareRequest, HardwareRequestItem, InventoryProduct, EvidencePhoto, Payment, Refund,
              NotificationEndpoint, NotificationEnvelope, AuditLog)
    return {model._meta.label: list(model.objects.order_by("pk").values()) for model in models}


def assert_failed_attempt(row, *, state, code, ambiguous, retryable, before):
    row.refresh_from_db()
    assert (row.state, row.last_error, row.attempt_count, row.ambiguous_count, row.retryable,
            row.provider_id, row.accepted_at, row.sent_at, row.claim_until) == (
        state, code, 1, int(ambiguous), retryable, "", None, None, None)
    assert (row.next_attempt_at is not None) is retryable
    after = snapshot()
    if row.channel == "whatsapp":
        # The one addition: the end of the window in which this first message may be tried again.
        envelope = next(item for item in after[NotificationEnvelope._meta.label] if item["id"] == row.envelope_id)
        assert parse_datetime(envelope["routing_snapshot"].pop(WHATSAPP_PROBE_DEADLINE)) > timezone.now()
    assert after == before


def assert_failure_receipts(before, *, space_id, integration, source):
    """A provider failure adds one redacted incident and one alert receipt."""
    from hashlib import sha256
    ids = {row["id"] for row in before}
    retained = list(AuditLog.objects.filter(pk__in=ids).order_by("pk").values())
    assert retained == before
    added = list(AuditLog.objects.exclude(pk__in=ids).order_by("pk"))
    assert [row.action for row in added] == ["operations.failure_opened",
        "operations.failure_observed", "operations.failure_alerted"]
    opened, observed, alerted = added
    incident_key = sha256((integration + ":delivery").encode()).hexdigest()
    identity = f"{source._meta.label_lower}:{source.pk}:{source.attempts}"
    assert [(row.makerspace_id, row.actor_id) for row in added] == [(space_id, None)] * 3
    assert opened.meta == {"incident_key": incident_key, "event": "delivery_attention_required",
                           "source_identity": identity}
    assert observed.meta == {"incident_key": incident_key, "incident_id": opened.pk, "source_identity": identity}
    assert alerted.meta == {**opened.meta, "incident_id": opened.pk, "escalation": False}
