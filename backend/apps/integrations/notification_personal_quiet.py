"""605(e): inbox immediately; optional push/SMS/WhatsApp wait for both quiet windows."""
import re
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext
from rest_framework import serializers


def validate(value):
    if value == {}:
        return value
    if not isinstance(value, dict) or set(value) != {"start", "end", "timezone"}:
        raise serializers.ValidationError(gettext("Choose a start time, end time and timezone."))
    if any(not isinstance(value[key], str) or not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", value[key])
            for key in ("start", "end")) or value["start"] == value["end"]:
        raise serializers.ValidationError(gettext("Choose different start and end times in HH:MM format."))
    try:
        if not isinstance(value["timezone"], str) or len(value["timezone"]) > 100:
            raise ValueError
        ZoneInfo(value["timezone"])
    except (ValueError, ZoneInfoNotFoundError):
        raise serializers.ValidationError(gettext("Choose a valid timezone."))
    return value


def until(envelope, channel, now):
    from .security_purpose import designated
    from .dispatch_policy import never_deferred
    if channel == "in_app" or designated(envelope) or never_deferred(envelope.stream, envelope.event):
        return None
    from .notification_personal_policy import preference_for
    saved = preference_for(envelope.makerspace, envelope.recipient, envelope.feature)
    schedule = getattr(saved, "quiet_hours", {}) if saved else {}
    from .quiet_hours import quiet_until
    ends = [quiet_until(envelope.makerspace, channel, now)]
    if schedule and channel in {"native_push", "sms", "whatsapp"}:
        try:
            validate(schedule)
            zone = ZoneInfo(schedule["timezone"])
            local = now.astimezone(zone)
            start, end = time.fromisoformat(schedule["start"]), time.fromisoformat(schedule["end"])
            clock = local.time().replace(tzinfo=None)
            inside = start <= clock < end if start < end else clock >= start or clock < end
            if inside:
                from apps.makerspaces.local_time import _wall_bound
                day = local.date() + timedelta(days=int(start > end and clock >= start))
                ends.append(_wall_bound(zone, datetime.combine(day, end), closing=True))
        except (serializers.ValidationError, ValueError, TypeError):
            # A corrupted retained preference never authorizes an immediate text.
            ends.append(now + timedelta(hours=1))
    return max((value for value in ends if value), default=None)


@transaction.atomic
def defer(delivery_id):
    from .models_contract import NotificationDelivery
    from .reminder_routing import lock_delivery_envelopes
    rows = NotificationDelivery.objects.filter(pk=delivery_id)
    tenant_ids = set(rows.values_list("makerspace_id", flat=True))
    rows = rows.filter(makerspace_id__in=tenant_ids)
    lock_delivery_envelopes(rows, makerspace_ids=tenant_ids)
    row = rows.select_for_update(of=("self",)).select_related("envelope__makerspace", "envelope__recipient").get()
    if row.state != "retrying" or row.claim_until:
        return False
    end = until(row.envelope, row.channel, timezone.now())
    if end:
        row.next_attempt_at = max(end, row.next_attempt_at or end)
        if row.attempt_count == 0:
            row.last_error = "quiet_hours"
        row.save(update_fields=["next_attempt_at", "last_error", "updated_at"])
        return True
    if row.last_error == "quiet_hours" and row.attempt_count == 0:
        row.next_attempt_at, row.last_error = None, ""
        row.save(update_fields=["next_attempt_at", "last_error", "updated_at"])
    return False


@transaction.atomic
def release(space, *, user_id=None, category=None, categories=None):
    """Only unattempted quiet work wakes; provider backoff/held receipts stay intact."""
    from apps.accounts import rbac
    from .models_contract import NotificationDelivery
    from .reminder_routing import lock_delivery_envelopes
    rows = rbac.scope_notification_policy(NotificationDelivery.objects.all(), makerspace_id=space.pk).filter(
        state="retrying", last_error="quiet_hours", attempt_count=0, claim_until__isnull=True)
    if user_id is not None:
        rows = rows.filter(envelope__recipient_id=user_id)
    if category is not None:
        rows = rows.filter(envelope__feature=category)
    if categories is not None:
        rows = rows.filter(envelope__feature__in=categories)
    rows = rows.filter(envelope_id__in=lock_delivery_envelopes(rows, makerspace_ids=(space.pk,)))
    ids = list(rows.order_by("pk").select_for_update(of=("self",)).values_list("pk", flat=True))
    rows.filter(pk__in=ids).update(next_attempt_at=timezone.now(), updated_at=timezone.now())
