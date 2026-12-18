"""Broadcast test/schedule/send bind to a real, sender-owned preview of the composer draft.

``EventBroadcastPreview`` rows (content digest, audience revision, count) are written only by
``broadcast_preview.create_preview``; a body without them 409s ``stale_version`` (tests/l2_local/helpers.py
``send_payload`` is the same recipe).
"""
from datetime import timedelta
from uuid import uuid4


def broadcast_values(operation, serializer, world):
    if not operation.view_key.startswith("apps.events.programme.broadcast"):
        return {}
    fields = getattr(serializer, "fields", {})
    if "preview_id" not in fields:
        return {}
    from django.utils import timezone
    from apps.events.models import EventBroadcast
    from apps.events.programme.broadcast_preview import create_preview
    from apps.events.models import EventBroadcastPreview
    campaign = world.objects.get("events.EventBroadcast") or EventBroadcast.objects.filter(
        event=world.objects["event"]).order_by("pk").first()
    if campaign is None:
        return {}
    campaign.refresh_from_db()
    preview = EventBroadcastPreview.objects.filter(campaign=campaign, created_by=world.actor).order_by("-pk").first()
    if preview is None:
        create_preview(campaign, world.actor, {"operation_id": uuid4(), "expected_version": campaign.version})
        campaign.refresh_from_db()
        preview = EventBroadcastPreview.objects.filter(campaign=campaign, created_by=world.actor).order_by("-pk").first()
    facts = {"expected_version": campaign.version, "preview_id": preview.pk, "revision": preview.revision,
             "recipient_count": preview.recipient_count, "confirm": True,
             "available_at": (timezone.now() + timedelta(days=1)).isoformat()}
    return {key: value for key, value in facts.items() if key in fields}
