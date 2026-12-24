"""Chat, push, inbox and digest notices of an archived space are cancelled like its mail (decision 2234).

The outbox sweep only skips archived spaces, so whatever waited would arrive as news once the space
returns. Archiving and unarchiving therefore retire every unfinished notice with the reason
``space_archived``. A notice whose provider result is unknown keeps its state: it may have arrived.

Archiving calls this BEFORE it writes ``archived_at``: a payment document closes through
``document_email_state.decide``, which refuses an archived space. Lock order as everywhere:
space, envelopes, deliveries, logs (``core.makerspace_admission``).
"""
from django.apps import apps
from django.db.models import F, Q
from django.utils import timezone
from rest_framework.exceptions import NotFound

from apps.audit import services as audit

from .held_mail import ARCHIVED_REASON, TASK_RETRY_WINDOW

UNKNOWN = ("unknown_provider_outcome", "ambiguous_timeout")
# An expired claim on another channel may have reached its provider; the next claim holds it as unknown.
LOCAL_CHANNELS = ("in_app", "email")


def cancel_held_notices(space, actor):
    """Retire the space's waiting notices; the caller holds the space lock. Returns the count."""
    now = timezone.now()
    count = _envelopes(space, now) + _room_messages(space, now)
    _browser_wakeups(space)
    if count:
        audit.record(actor, "space_control.held_notices_cancelled", makerspace=space, target=space,
                     meta={"count": count, "reason_code": ARCHIVED_REASON})
    return count


def _waiting_deliveries(space, now):
    from apps.integrations.models import EmailLog
    from apps.integrations.models_contract import NotificationDelivery
    maybe_mailed = EmailLog.objects.filter(
        makerspace_id=space.pk, source_kind="notification.envelope", source_id__isnull=False,
        source_metadata__canonical_acceptance__in=["sending", "unknown"]).order_by().values("source_id")
    rows = NotificationDelivery.objects.filter(makerspace_id=space.pk, historical=False).filter(
        Q(state__in=["retrying", "held"]) | Q(state="failed", retryable=True)).filter(
        Q(claim_until__isnull=True) | Q(claim_until__lte=now, channel__in=LOCAL_CHANNELS)).exclude(
        Q(state="held") & (Q(ambiguous_count__gt=0) | Q(last_error__in=UNKNOWN))).exclude(
        channel="email", envelope_id__in=maybe_mailed)
    if apps.is_installed("apps.notifications"):
        children = apps.get_model("notifications", "MemberPushDelivery")
        rows = rows.exclude(pk__in=children.objects.filter(
            status__in=["sending", "held"], envelope_delivery__makerspace_id=space.pk).values("envelope_delivery_id"))
    return rows


def _envelopes(space, now):
    from apps.integrations.models_contract import NotificationDelivery, NotificationEnvelope
    from apps.integrations.notification_wa_callback_apply import WHATSAPP_FALLBACK_PENDING
    from apps.integrations.reminder_routing import lock_delivery_envelopes

    deliveries = _waiting_deliveries(space, now)
    envelopes = NotificationEnvelope.objects.filter(makerspace_id=space.pk)
    fallback = Q(**{f"routing_snapshot__{WHATSAPP_FALLBACK_PENDING}": True})
    lock_delivery_envelopes(envelopes=envelopes.filter(
        Q(processed_at__isnull=True) | fallback | Q(pk__in=deliveries.order_by().values("envelope_id"))))
    ids = list(deliveries.order_by("pk").select_for_update(of=("self",)).values_list("pk", "envelope_id"))
    NotificationDelivery.objects.filter(pk__in=[pk for pk, _ in ids]).update(
        state="skipped", last_error=ARCHIVED_REASON, retryable=False, claim_until=None,
        next_attempt_at=None, updated_at=now)
    for row in envelopes.filter(fallback).only("pk", "routing_snapshot"):
        row.routing_snapshot.pop(WHATSAPP_FALLBACK_PENDING)
        envelopes.filter(pk=row.pk).update(routing_snapshot=row.routing_snapshot)
    # An open envelope would choose its next channel, so it is closed too, even without a delivery yet.
    document = Q(source_kind="payments.document", event="document_issued")
    waiting = envelopes.filter(processed_at__isnull=True)
    closed = {envelope.pk for envelope in waiting.filter(document) if _close_document(envelope, now)}
    others = set(waiting.exclude(document).values_list("pk", flat=True))
    envelopes.filter(pk__in=others).update(processed_at=now)
    # A notice is counted once, however many channels it still had open.
    return len(closed | others | {envelope_id for _, envelope_id in ids})


def _close_document(envelope, now):
    """A document mail ends through its own admission, so no later pass may send it."""
    from apps.integrations.document_email_state import decide, envelope_identity
    from apps.integrations.models_contract import NotificationEnvelope
    from apps.tenant_migration.gate_errors import SourceMigrationGateError
    try:
        identity = envelope_identity(envelope)
        state = decide(**identity, event="inspect").intent.state
        if state in {"initial_pending", "recovery_approved"}:
            decide(**identity, event="permanent", reason=ARCHIVED_REASON)
        return bool(decide(**identity, event="complete", perform=lambda: NotificationEnvelope.objects.filter(
            pk=envelope.pk, processed_at__isnull=True).update(processed_at=now)).value)
    except (ValueError, NotFound, SourceMigrationGateError):
        # No live owner left to mail, or a cutover closed the source: its worker is refused as well.
        return False


def _room_messages(space, now):
    from apps.integrations.delivery_lease import new_token
    from apps.integrations.mail_providers.budget_config import free_profile
    from apps.integrations.models import NotificationDeliveryLog
    retry = Q(status="failed", error__startswith="notification_delivery_failed")
    retry &= Q(attempts__lt=4) if free_profile() else Q(updated_at__gte=now - TASK_RETRY_WINDOW)
    return NotificationDeliveryLog.objects.filter(
        Q(status="pending") | retry, makerspace_id=space.pk).update(
        status="skipped", error=ARCHIVED_REASON, lease_token=new_token(), updated_at=now)


def _browser_wakeups(space):
    """A wake-up says only "open your inbox"; an old one says nothing new."""
    if apps.is_installed("apps.notifications"):
        apps.get_model("notifications", "BrowserFirebaseRegistration").objects.filter(
            makerspace_id=space.pk, wake_pending_seq__gt=F("wake_sent_seq")).update(
            wake_sent_seq=F("wake_pending_seq"), wake_retry_at=None)
