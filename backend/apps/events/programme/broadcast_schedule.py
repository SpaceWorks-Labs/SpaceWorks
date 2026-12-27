"""DB deadlines are authoritative; broker timers are only a delivery hint."""

from django.utils.translation import gettext
from datetime import timedelta

from celery import shared_task
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import APIException, Throttled, ValidationError

from apps.audit.services import record
from apps.events.broadcasts import authorize
from apps.events.models_broadcasts import EventBroadcast, EventBroadcastPreview
from apps.events.services_broadcasts import locked_event
from apps.integrations.broadcasts_worker import enqueue, recover_for_tenants
from apps.makerspaces.guards import SurfaceOff

from .broadcast_preview import audience_proof, campaign_command, content_digest
from .commands import ProgrammeConflict


def cancel_composer(campaign, actor, payload):
    def cancel(row, locked_actor):
        if row.render_schema_version != 2:
            raise ValidationError(gettext("Use the legacy cancellation action for this campaign."))
        from apps.events.services_broadcasts import cancel_locked
        row = cancel_locked(row, locked_actor)
        return {"campaign_id": row.pk, "state": row.status, "version": row.version}
    campaign_command(campaign, actor, "broadcast.cancel", payload, cancel)
    result = EventBroadcast.objects.get(pk=campaign.pk, event_id=campaign.event_id)
    authorize(result, actor)
    return result


HOLD = timedelta(seconds=5)


def _confirm_locked(row, locked_actor, payload, *, available_at, hold):
    if row.status != "draft" or row.render_schema_version != 2:
        raise ProgrammeConflict("invalid_transition", gettext("Only a composer draft can be scheduled."))
    if payload["confirm"] is not True:
        raise ValidationError({"confirm": gettext("Confirm the selected audience before sending.")})
    now = timezone.now()
    if available_at is None:
        available_at = now + HOLD
    elif available_at < now + HOLD:
        raise ValidationError({"available_at": gettext("Choose a send time at least five seconds from now.")})
    preview = EventBroadcastPreview.objects.filter(pk=payload["preview_id"], campaign=row,
                                                    created_by=locked_actor).first()
    count, revision = audience_proof(row)
    if (preview is None or preview.content_sha256 != content_digest(row)
            or payload["revision"] != preview.revision or revision != preview.revision
            or payload["recipient_count"] != preview.recipient_count or count != preview.recipient_count):
        raise ProgrammeConflict("stale_version", gettext("The audience or event changed. Preview it again."))
    if EventBroadcast.objects.filter(makerspace=row.makerspace,
            queued_at__gte=now - timedelta(hours=1)).count() >= 10:
        raise Throttled(detail=gettext("Limit of 10 broadcasts per hour for this makerspace."))
    row.status = "scheduled"
    row.available_at = available_at
    row.confirmed_preview = preview
    row.queued_at = now
    row.undo_hold = hold
    row.version += 1
    row.save(update_fields=["status", "available_at", "confirmed_preview", "queued_at", "undo_hold",
                            "version", "updated_at"])
    if hold:
        record(locked_actor, "event.broadcast_held", makerspace=row.makerspace, target=row,
               meta={"count": count, "preview_id": preview.pk, "version": row.version})
    else:
        record(locked_actor, "event.broadcast.scheduled", makerspace=row.makerspace, target=row,
               meta={"count": count, "preview_id": preview.pk, "version": row.version})
    if hold:
        # Broker timers are only a hint: the minute sweep releases it if this is lost.
        transaction.on_commit(_release_hint, robust=True)
    return {"campaign_id": row.pk, "state": row.status, "version": row.version}


def _release_hint():
    try:
        resume_scheduled_broadcasts.apply_async(countdown=HOLD.total_seconds() + 1)
    except Exception:
        pass


def schedule(campaign, actor, payload):
    def confirm(row, locked_actor):
        return _confirm_locked(row, locked_actor, payload, available_at=payload["available_at"], hold=False)
    campaign_command(campaign, actor, "broadcast.schedule", payload, confirm)
    result = EventBroadcast.objects.get(pk=campaign.pk, event_id=campaign.event_id)
    authorize(result, actor)
    return result


def send_now(campaign, actor, payload):
    """Send = schedule at confirmation + 5 s; cancel inside the hold is the undo."""
    def confirm(row, locked_actor):
        return _confirm_locked(row, locked_actor, payload, available_at=None, hold=True)
    campaign_command(campaign, actor, "broadcast.send", payload, confirm)
    result = EventBroadcast.objects.get(pk=campaign.pk, event_id=campaign.event_id)
    authorize(result, actor)
    return result


@transaction.atomic
def release_due(campaign_id):
    candidate = EventBroadcast.objects.filter(pk=campaign_id).first()
    if candidate is None:
        return
    event = locked_event(candidate.event, candidate.created_by)
    row = EventBroadcast.objects.select_for_update().get(pk=candidate.pk, event=event)
    row.event = event
    row.makerspace = event.makerspace
    if row.status != "scheduled" or row.available_at is None or row.available_at > timezone.now():
        return
    from django.http import Http404
    try:
        authorize(row, row.created_by)
    except SurfaceOff:
        return  # An operator can re-enable delivery without recreating the campaign.
    except (APIException, Http404):  # 1204: a sender with no staff standing left is a 404, still a refusal
        row.status, row.completed_at = "cancelled", timezone.now()
    else:
        row.status = "queued"
        transaction.on_commit(lambda: enqueue("event_broadcast", row.pk), robust=True)
    row.version += 1
    row.save(update_fields=["status", "completed_at", "version", "updated_at"])
    record(None, f"event.broadcast.{row.status}", makerspace=row.makerspace, target=row,
           meta={"version": row.version})


@shared_task
def resume_scheduled_broadcasts():
    """G wires this task to periodic recovery; it also works after enqueue loss."""
    from apps.makerspaces.scheduled_scope import live_space_ids
    from apps.makerspaces.servability import servable_q
    from apps.operations.cloud_jobs import rotation
    # A closed space, or one with event broadcasts switched off, releases nothing; the rows wait (#183B).
    # Another switch, or an error, can hold a row back as well, so each run takes the next ones in turn.
    due = EventBroadcast.objects.filter(servable_q("makerspace"), status="scheduled", available_at__lte=timezone.now(),
                                        makerspace_id__in=live_space_ids("events.broadcasts"))
    ids = rotation.take(due, "event-broadcast-schedule", 200)
    rows = list(due.filter(pk__in=ids).order_by("available_at", "pk").values_list("makerspace_id", "pk"))
    counts = {"skipped": 0}
    recover_for_tenants(((space_id, (pk,)) for space_id, pk in rows),
        operation="event_broadcast_schedule", counts=counts, callback=release_due)
    return counts
