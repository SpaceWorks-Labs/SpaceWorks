"""Read the same counters and limits used by quota enforcement."""

from django.conf import settings
from django.utils import timezone

from apps.makerspaces import limits
from apps.makerspaces.limits_usage import _COUNTERS

COUNTER_APPS = {"events": "events", "bookings": "bookings"}


def usage_snapshot(makerspace):
    from apps.integrations.models import DailyNotificationCounter
    from apps.makerspaces.local_time import to_local

    notifications = dict(DailyNotificationCounter.objects.filter(
        makerspace=makerspace, day=to_local(makerspace, timezone.now()).date(),
    ).values_list("channel", "count"))
    return _snapshot(makerspace, lambda key: _COUNTERS[key](makerspace), notifications)


def usage_snapshots(spaces):
    """``{makerspace_id: usage_snapshot(space)}`` with one aggregate query per counter (decision 2080).

    The hosting switch is read once for the whole build, and the stored hosting types and plan
    assignments of all the spaces are read once each (line-operations-01-r3 F1), so the limits cost
    no per-space query; only the NEW-family usage of a space that limits such a key is read per space.
    """
    from apps.managed_hosting.availability import hosting_enabled_snapshot, hosting_rows_snapshot
    from apps.makerspaces.usage_snapshot_grouped import GROUPED_COUNTERS, notification_counts

    spaces = list(spaces)
    grouped = {}

    def count(space):
        def used(key):
            if key not in GROUPED_COUNTERS:
                return _COUNTERS[key](space)
            if key not in grouped:
                grouped[key] = GROUPED_COUNTERS[key](spaces)
            return grouped[key].get(space.pk, 0)
        return used

    with hosting_enabled_snapshot(), hosting_rows_snapshot(space.pk for space in spaces):
        notifications = notification_counts(spaces) if spaces else {}
        return {space.pk: _snapshot(space, count(space), notifications.get(space.pk, {})) for space in spaces}


def _snapshot(makerspace, count, notifications):
    from apps.makerspaces.limit_registry import area_of
    from apps.managed_hosting.limit_catalogue import AMOUNT_KEYS, amount_usage, NEW_KEYS, effective_limit, label_of, registry_keys, unit_of, used_of

    resources = []
    # Owner rule 261: every registry key, grouped by console area (not only the old numeric keys).
    for key in registry_keys():
        if key in NEW_KEYS:
            limit = effective_limit(makerspace, key)
            # The new keys are counted only while limited: a snapshot runs per space on dashboards.
            used = used_of(makerspace, key) if limit is not None else None
        else:
            if COUNTER_APPS.get(key) in settings.TOMBSTONED_APPS or key in limits.CAP_LIMIT_KEYS:
                used = None  # a per-file cap has nothing to count
            else:
                used = count(key) if key in _COUNTERS else notifications.get(key, 0)
            limit = limits.resource_limit(makerspace, key)
        resources.append({
            "key": key, "label": label_of(key), "area": area_of(key),
            "used": used, "limit": limit, "unit": unit_of(key),
        })
        if key in AMOUNT_KEYS and limit is not None:
            resources[-1].update(amount_usage(makerspace, key, limit))
    return {
        "makerspace_id": makerspace.pk,
        "managed": not limits.is_self_host(),
        "resources": resources,
    }
