"""Audited draft/queue/cancel services; tenant lock serializes the hourly quota."""

from django.utils.translation import gettext
from datetime import datetime, timedelta

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import Throttled, ValidationError

from apps.accounts.rbac import Action
from apps.audit.services import record
from apps.core.lock_order import lock_domain_parent
from apps.encryption.write_fence import assert_mapped_write_allowed
from apps.integrations.broadcasts_templates import validate_strings
from apps.integrations.broadcasts_worker import enqueue
from apps.makerspaces.guards import require_module_locked
from apps.makerspaces.member_unit_scope import require_space_wide
from apps.tenant_migration.gate_runtime import assert_write_allowed
from .broadcasts import PLACEHOLDERS, authorize
from .models import BookableSpace
from .models_broadcasts import BookingBroadcast
from apps.bookings.constants import LIVE_BOOKING_STATUSES


def locked_space(space):
    assert_write_allowed(space.makerspace_id)
    assert_mapped_write_allowed(space.makerspace_id)
    space = lock_domain_parent((space.makerspace_id,), BookableSpace.objects.all(), role="write").get(pk=space.pk)
    makerspace = require_module_locked(space.makerspace_id, "bookings")
    space.makerspace = makerspace
    return space


@transaction.atomic
def compose(space, actor, *, subject, body, window_start, window_end, statuses=None):
    space = locked_space(space)
    statuses = ["confirmed"] if statuses is None else statuses
    now = timezone.now()
    if (not isinstance(window_start, datetime) or not isinstance(window_end, datetime)
            or timezone.is_naive(window_start) or timezone.is_naive(window_end)
            or window_start < now - timedelta(minutes=1) or window_end <= now or window_end <= window_start
            or window_end > now + timedelta(days=366)):
        raise ValidationError(gettext("Choose a future window ending within 366 days."))
    if (not isinstance(statuses, list) or not statuses
            or any(not isinstance(status, str) or status not in set(LIVE_BOOKING_STATUSES) for status in statuses)):
        raise ValidationError({"statuses": gettext("Choose pending and/or confirmed reservations.")})
    validate_strings(subject, body, PLACEHOLDERS)
    campaign = BookingBroadcast(space=space, makerspace=space.makerspace, created_by=actor,
        subject=subject, body=body, window_start=window_start, window_end=window_end, statuses=sorted(set(statuses)))
    authorize(campaign, actor)
    campaign.save()
    record(actor, "booking.broadcast.created", makerspace=space.makerspace, target=campaign)
    return campaign


@transaction.atomic
def change(campaign, actor, action):
    space = locked_space(campaign.space)
    campaign = BookingBroadcast.objects.select_for_update().get(pk=campaign.pk, space=space)
    authorize(campaign, actor)
    now = timezone.now()
    if action == "queue":
        if campaign.status != "draft" or campaign.window_end <= now:
            raise ValidationError(gettext("Only drafts with a future window can be queued."))
        if campaign.created_by_id != actor.pk:
            # The audience follows the author, so unit-limited staff send only what they wrote (decision 2301).
            require_space_wide(actor, space.makerspace_id, Action.MANAGE_BOOKINGS)
        if BookingBroadcast.objects.filter(makerspace=space.makerspace,
                queued_at__gte=now - timedelta(hours=1)).count() >= 10:
            raise Throttled(detail=gettext("Limit of 10 broadcasts per hour for this makerspace."))
        campaign.status, campaign.queued_at = "queued", now
    elif action == "cancel" and campaign.status in {"draft", "queued", "sending"}:
        campaign.status, campaign.completed_at = "cancelled", now
    else:
        raise ValidationError(gettext("This campaign cannot be changed in its current state."))
    campaign.save(update_fields=["status", "queued_at", "completed_at", "updated_at"])
    record(actor, f"booking.broadcast.{campaign.status}", makerspace=space.makerspace, target=campaign)
    if action == "queue":
        transaction.on_commit(lambda: enqueue("booking_broadcast", campaign.pk), robust=True)
    return campaign
