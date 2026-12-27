"""A paused host space: notices about its events wait, they are not dropped (review of 8cd24f8bc).

Suspension is reversible, so a waiting notice claims nothing and uses no attempt. When the space is back
each one passes its ordinary live check, and news that was held about an event which has started since is
ended, unless it says the event was cancelled or completed. Archived and purged spaces still end them.
"""
from datetime import timedelta

from django.utils import timezone

HELD = "held_for_paused_host"
ASK_AGAIN = timedelta(minutes=5)
AHEAD_ONLY = frozenset({"events.lifecycle", "events.grant_staff"})  # news of a date: false once it has started
STILL_TRUE = frozenset({"cancelled", "series_cancelled", "completed", "series_completed"})
ENVELOPE_MAIL = frozenset({"notification.envelope", "notification.direct"})


def _event(envelope):
    from apps.tenant_rls.context import capability_context

    from .models import Event
    event_id = (envelope.context or {}).get("event_id")
    if not event_id:
        return None
    with capability_context("notification_fanout", label="events.addressed_notice"):
        return Event.objects.select_related("makerspace").filter(pk=event_id).first()


def _paused(event):
    from apps.makerspaces.servability import SUSPENDED
    return bool(event and event.makerspace.lifecycle_state == SUSPENDED and event.makerspace.archived_at is None)


def hold(envelope):
    """True when the worker must not send this envelope: kept for later, or out of date after a pause."""
    from apps.integrations.models_contract import NotificationEnvelope
    from apps.tenant_rls.context import tenant_context

    from .notification_sources import _drop
    event = _event(envelope)
    if _paused(event):
        NotificationEnvelope.objects.filter(pk=envelope.pk, makerspace_id=envelope.makerspace_id).update(
            available_at=timezone.now() + ASK_AGAIN, routing_snapshot={**envelope.routing_snapshot, HELD: True})
        return True
    if (event and envelope.routing_snapshot.get(HELD) and envelope.source_kind in AHEAD_ONLY
            and envelope.event not in STILL_TRUE and event.starts_at <= timezone.now()):
        with tenant_context({envelope.makerspace_id}, label="events.addressed_notice"):
            _drop(envelope)
        return True
    return False


def mail_waits(log):
    """A retry of an envelope's mail waits too: its live check would skip it for good."""
    from apps.integrations.models_contract import NotificationEnvelope
    if log.source_kind not in ENVELOPE_MAIL:
        return False
    envelope = NotificationEnvelope.objects.filter(pk=log.source_id, makerspace_id=log.makerspace_id).first()
    return bool(envelope and _paused(_event(envelope)))
