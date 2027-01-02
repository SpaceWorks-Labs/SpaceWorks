"""Decision 2082: evidence rollup buckets are the space's local calendar days.

`ReportRollupCursor.bucket_zones` lists the zone of each run of buckets, oldest first:
``[{"from": <ISO instant or None>, "zone": <IANA name>}]``. A cursor that predates local days
recorded nothing: its buckets used the deployment zone. On the first finalisation after this
change that zone is recorded and the space's zone starts at its first local midnight at or
after the last finalised bucket end. A later zone change does the same from the cursor's
watermark. The bucket between the watermark and that midnight stays in the old zone, so
consecutive buckets never leave a gap or overlap, and finalised revisions keep their bounds.
"""
from datetime import datetime
from types import SimpleNamespace

from django.conf import settings
from django.utils import timezone

from apps.makerspaces.local_time import local_day_bounds, to_local


def deployment_zone_name():
    return getattr(timezone.get_current_timezone(), "key", None) or settings.TIME_ZONE


def local_date(zone_name, instant):
    """The calendar date of ``instant`` in the named zone."""
    return to_local(SimpleNamespace(timezone=zone_name), instant).date()


def day_bounds(zone_name, instant):
    """UTC [start, end) of the local day in ``zone_name`` that holds ``instant``."""
    return local_day_bounds(SimpleNamespace(timezone=zone_name), local_date(zone_name, instant))


def segments(cursor):
    """``[(from or None, zone name)]`` for a cursor; the deployment zone when none is recorded."""
    rows = (cursor.bucket_zones if cursor is not None else None) or [{"from": None, "zone": deployment_zone_name()}]
    return [(datetime.fromisoformat(row["from"]) if row["from"] else None, row["zone"]) for row in rows]


def zone_at(zones, instant):
    name = zones[0][1]
    for start, zone_name in zones:
        if start is None or start <= instant:
            name = zone_name
    return name


def boundary_at_or_before(zones, instant):
    start = day_bounds(zone_at(zones, instant), instant)[0]
    cuts = [cut for cut, _ in zones if cut is not None and start < cut <= instant]
    return max(cuts, default=start)


def next_boundary(zones, instant):
    end = day_bounds(zone_at(zones, instant), instant)[1]
    return min([cut for cut, _ in zones if cut is not None and instant < cut < end], default=end)


def record_zone(cursor, makerspace):
    """Record the space's zone on a locked cursor; returns True when ``bucket_zones`` changed."""
    target = makerspace.timezone
    rows = list(cursor.bucket_zones or [])
    watermark = cursor.rolled_through
    if not rows:
        rows = [{"from": None, "zone": target if watermark is None else deployment_zone_name()}]
    # A run that starts after the watermark holds no finalised bucket yet; replace it.
    while len(rows) > 1 and (watermark is None or datetime.fromisoformat(rows[-1]["from"]) > watermark):
        rows.pop()
    if rows[-1]["zone"] != target:
        if watermark is None:
            rows = [{"from": None, "zone": target}]
        elif len(rows) > 1 and datetime.fromisoformat(rows[-1]["from"]) == watermark:
            # line-operations-01-r4 L1: a run starting AT the watermark holds no finalised bucket either, but
            # its cut ends the finalised bucket before it; keep the cut and change only the zone.
            rows[-1] = {"from": rows[-1]["from"], "zone": target}
        else:
            start, end = day_bounds(target, watermark)
            rows.append({"from": (watermark if start == watermark else end).isoformat(), "zone": target})
    changed = rows != (cursor.bucket_zones or [])
    cursor.bucket_zones = rows
    return changed


def planned_segments(cursor, makerspace):
    """The segments the next finalisation will use, without writing: what a live reader groups by."""
    probe = SimpleNamespace(bucket_zones=list(cursor.bucket_zones or []) if cursor is not None else [],
                            rolled_through=cursor.rolled_through if cursor is not None else None)
    record_zone(probe, makerspace)
    return segments(probe)
