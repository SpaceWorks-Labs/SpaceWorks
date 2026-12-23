from collections import defaultdict

from apps.evidence.models import EvidenceObjectRetentionState, EvidencePhoto
from apps.operations.models import ReportMetricRollup, ReportRollupCursor
from apps.operations.report_rollup_zones import (
    boundary_at_or_before, local_date, next_boundary, planned_segments, segments, zone_at,
)
from apps.operations.report_rollups import METRICS, REPORT_KEY, SOURCE_MODULE, _attached_ids
from apps.operations.report_types import ReportResult
from apps.operations.reports_common import limited, report_spaces


FIELDS = (
    "period", "evidence_type", "created_count", "attached_count",
    "unattached_count", "object_live_count", "object_expired_count",
    "metadata_retained_count", "bytes", "attachment_rate_percent",
)


def build_evidence_compliance(makerspace_id, *, limit=None, date_range=None, grain="day"):
    aggregate = makerspace_id is None
    records = []
    sources = set()
    watermarks = []
    for space in report_spaces(makerspace_id, SOURCE_MODULE):
        cursor = ReportRollupCursor.objects.filter(makerspace=space, source_module=SOURCE_MODULE).first()
        if cursor and cursor.rolled_through:
            watermarks.append(cursor.rolled_through)
        buckets = _rolled_buckets(space.id, date_range, cursor)
        if buckets:
            sources.add("rollup")
        live_start = cursor.rolled_through if cursor and cursor.rolled_through else None
        # Decision 2082: each bucket is read in the zone it was finalised in; live rows in the zone
        # their bucket will be finalised in.
        live = _live_buckets(space.id, date_range, live_start, zones=planned_segments(cursor, space))
        if live:
            sources.add("live")
        _merge(records, space.id, aggregate, buckets, live, grain=grain)
    source = "hybrid" if len(sources) > 1 else next(iter(sources), "live")
    fields = (("makerspace_id",) + FIELDS) if aggregate else FIELDS
    return ReportResult(fields, limited(records, limit), {
        "source": source, "grain": grain,
        "rollup_through": min(watermarks) if watermarks else None,
    })


def _rolled_buckets(space_id, date_range, cursor):
    if cursor is None or cursor.rolled_through is None:
        return {}
    qs = ReportMetricRollup.objects.filter(
        makerspace_id=space_id, report_key=REPORT_KEY,
        bucket_start__lt=cursor.rolled_through,
    ).order_by("bucket_start", "dimension_key", "metric_key", "-revision")
    if date_range:
        start, end = date_range
        if start:
            qs = qs.filter(bucket_start__gte=start)
        if end:
            qs = qs.filter(bucket_start__lt=end)
    latest = {}
    for row in qs:
        key = (row.bucket_start, row.dimension_key, row.metric_key)
        latest.setdefault(key, row)
    zones = segments(cursor)
    grid_end = {}
    buckets = defaultdict(dict)
    for (bucket, _dimension, metric), row in latest.items():
        # line-operations-01-r3 F3: only buckets this cursor's zones produce are read. A revision imported
        # from another deployment (or written under another zone) is kept but not read; the destination
        # re-derives the same photos into its own local-day buckets.
        # r4 F2: its end must be the grid's end too (a legacy UTC day on a London spring-forward day starts
        # on the grid but overlaps the next local day).
        if bucket not in grid_end:
            on_grid = boundary_at_or_before(zones, bucket) == bucket
            grid_end[bucket] = next_boundary(zones, bucket) if on_grid else None
        if grid_end[bucket] is None or row.source_cutoff != grid_end[bucket]:
            continue
        evidence_type = row.dimensions["evidence_type"]
        # F2: a short bucket before a zone cut-over and the first bucket after it can share a local date;
        # they are disjoint, so their values add up.
        cell = buckets[(local_date(zone_at(zones, bucket), bucket), evidence_type)]
        cell[metric] = cell.get(metric, 0) + row.value
    return buckets


def _live_buckets(space_id, date_range, live_start, *, zones=None):
    zones = zones or segments(None)
    qs = EvidencePhoto.objects.filter(makerspace_id=space_id)
    if live_start:
        qs = qs.filter(created_at__gte=live_start)
    if date_range:
        start, end = date_range
        if start:
            qs = qs.filter(created_at__gte=start)
        if end:
            qs = qs.filter(created_at__lt=end)
    rows = defaultdict(lambda: defaultdict(int))
    photos = qs.values_list("created_at", "evidence_type", "size_bytes", "object_retention_state__status")
    for created_at, evidence_type, size_bytes, retention_status in photos.iterator(chunk_size=200):
        key = (local_date(zone_at(zones, created_at), created_at), evidence_type)
        rows[key]["created_count"] += 1
        state_metric = (
            "object_expired_count" if retention_status == EvidenceObjectRetentionState.Status.EXPIRED
            else "object_live_count"
        )
        rows[key][state_metric] += 1
        rows[key]["metadata_retained_count"] += 1
        rows[key]["bytes"] += size_bytes or 0
    ids = qs.values_list("id", flat=True)
    attached = _attached_ids(space_id, ids)
    for evidence_type, attached_ids in attached.items():
        dates = qs.filter(id__in=attached_ids).values_list("created_at", flat=True)
        for created_at in dates.iterator(chunk_size=200):
            rows[(local_date(zone_at(zones, created_at), created_at), evidence_type)]["attached_count"] += 1
    for values in rows.values():
        values["unattached_count"] = values["created_count"] - values["attached_count"]
    return rows


def _merge(records, space_id, aggregate, *sources, grain):
    merged = defaultdict(lambda: defaultdict(int))
    for source in sources:
        for (period, evidence_type), metrics in source.items():
            period = period.replace(day=1) if grain == "month" else period
            target = merged[(period, evidence_type)]
            for metric in METRICS:
                target[metric] += metrics.get(metric, 0)
    for (period, evidence_type), metrics in sorted(merged.items()):
        created = metrics["created_count"]
        row = {
            "period": period, "evidence_type": evidence_type, **metrics,
            "attachment_rate_percent": round(float(metrics["attached_count"] / created * 100), 2) if created else None,
        }
        if aggregate:
            row["makerspace_id"] = space_id
        records.append(row)
