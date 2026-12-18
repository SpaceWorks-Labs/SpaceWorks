"""Decision 960 (item 7): the page's live-counts section. Aggregates only, scoped to one space.

Never per-person data. Any figure below `MIN_PUBLIC_COUNT` (zero included) is suppressed to
"fewer than 5" so a tiny space cannot be singled out. Raw figures are cached per space for a
few minutes; the cache key carries the space id so one tenant never reads another's numbers.
"""

import time

from django.core.cache import cache
from django.utils import timezone
from apps.accounts.staff_identity import person_q
from .platform import module_enabled

MIN_PUBLIC_COUNT = 5
CACHE_SECONDS = 300
KEYS = (("members", "show_members"), ("items_available", "show_items_available"),
        ("events_this_month", "show_events_this_month"))


def _members(space):
    from .models import MakerspaceMembership
    return MakerspaceMembership.objects.filter(
        person_q("user__"), makerspace=space, status="active", user__is_active=True,
        user__access_status="active", user__is_tenant_dump_stub=False).count()


def _items_available(space):
    """Public, non-archived products that currently read Available or Limited. Hidden-mode and
    event-only products are not counted, so this never leaks a hidden figure."""
    from apps.inventory.models import InventoryProduct
    from apps.inventory.public_availability import get_public_availability
    rows = (get_public_availability(row) for row in InventoryProduct.objects.filter(
        makerspace=space, is_public=True, is_archived=False))
    return sum(1 for row in rows if row and row.get("label") in ("Available", "Limited"))


def _events_this_month(space):
    from .public_page_derived import month_event_count
    return month_event_count(space)


_COUNTERS = {"members": _members, "items_available": _items_available, "events_this_month": _events_this_month}


LOCK_SECONDS = 30
WAIT_STEPS, WAIT_SLEEP = 20, 0.1


def _raw(space, wanted):
    """Cached raw figures, computed by ONE request on a cold key (REVIEW-960 F9).

    `cache.add` is the single-flight lock: the request that wins computes and stores; the rest poll the
    key briefly and read its result. A holder that dies leaves the lock to expire in LOCK_SECONDS, and a
    waiter that never sees a value computes it itself, so the page never fails on the lock.
    """
    key = f"page-live-counts:{space.pk}:{','.join(wanted)}"
    values = cache.get(key)
    if values is not None:
        return values
    lock = f"{key}:lock"
    if not cache.add(lock, 1, LOCK_SECONDS):
        for _ in range(WAIT_STEPS):
            time.sleep(WAIT_SLEEP)
            values = cache.get(key)
            if values is not None:
                return values
    try:
        values = {name: _COUNTERS[name](space) for name in wanted}
        cache.set(key, values, CACHE_SECONDS)
    finally:
        cache.delete(lock)
    return values


def _members_consent_current(space):
    """Withdrawing consent in the draft hides the figure at once, as the stats section does."""
    page = getattr(space, "public_page", None)
    return bool(page and page.draft_revision_id and any(
        row["type"] == "live_counts" and row["enabled"] and row["payload"].get("show_members")
        for row in page.draft_revision.document["sections"]))


def _catalogue_open(owner):
    from .public_page_derived import public_catalogue_open
    return public_catalogue_open(owner)


def live_counts(owner, payload):
    wanted = [name for name, flag in KEYS if payload.get(flag)]
    if "members" in wanted and not (module_enabled(owner, "membership") and _members_consent_current(owner)):
        wanted.remove("members")
    if "items_available" in wanted and not _catalogue_open(owner):
        wanted.remove("items_available")
    if "events_this_month" in wanted and not module_enabled(owner, "events"):
        wanted.remove("events_this_month")
    if not wanted:
        return None
    raw = _raw(owner, wanted)
    metrics = [{"key": name, "value": None if raw[name] < MIN_PUBLIC_COUNT else raw[name],
                "suppressed": raw[name] < MIN_PUBLIC_COUNT} for name in wanted]
    return {"title": payload.get("title", ""), "metrics": metrics}


def month_bounds(now=None, space=None):
    """[start, end) of the calendar month holding `now`; with a `space` it is the SPACE's local month (decision 627)."""
    if space is not None:
        from datetime import date
        from .local_time import local_day_bounds, to_local
        local = to_local(space, now or timezone.now())
        first = date(local.year, local.month, 1)
        following = date(first.year + (first.month == 12), first.month % 12 + 1, 1)
        return local_day_bounds(space, first)[0], local_day_bounds(space, following)[0]
    now = timezone.localtime(now or timezone.now())
    start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    end = start.replace(year=start.year + (start.month == 12), month=start.month % 12 + 1)
    return start, end
