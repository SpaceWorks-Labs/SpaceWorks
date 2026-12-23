"""One committed day at a time; preserve historical revisions and resume cursor."""
from datetime import datetime

from django.db import transaction
from django.utils import timezone

from apps.makerspaces.scheduled_scope import live_space_ids
from apps.makerspaces.servability import servable_queryset
from apps.operations.report_rollup_zones import boundary_at_or_before, next_boundary, segments
from apps.operations.report_rollups import _rollup_start, finalize_evidence_rollups, prepare_cursor
from apps.tenant_migration.gate_runtime import fanout_tenant_write

from .contracts import BudgetExpired, ChunkResult


def chunk(context):
    from apps.makerspaces.models import Makerspace
    checkpoint = dict(context.checkpoint)
    # The run's clock; each space finalises its own local days that ended by then (decision 2082).
    target = datetime.fromisoformat(checkpoint["target"]) if checkpoint.get("target") else timezone.now()
    processed = 0
    spaces = servable_queryset(Makerspace.objects.filter(pk__in=live_space_ids("reports"))).order_by("pk")
    if checkpoint.get("space"):
        spaces = spaces.filter(pk__gte=checkpoint["space"])
    counts = {"skipped": 0}
    try:
        for space in spaces[:context.limit]:
            context.check()
            next_space = {"space": space.pk + 1, "target": target.isoformat()}
            with fanout_tenant_write(space.pk, operation="report_rollup", counts=counts) as allowed:
                if not allowed:
                    checkpoint = next_space
                    continue
                with transaction.atomic():
                    cursor = prepare_cursor(space)
                zones = segments(cursor)
                through = boundary_at_or_before(zones, target)
                day = (datetime.fromisoformat(checkpoint["day"]) if checkpoint.get("space") == space.pk
                       and checkpoint.get("day") else _rollup_start(space, cursor, through, None))
                while day < through:
                    checkpoint = {"space": space.pk, "day": day.isoformat(), "target": target.isoformat()}
                    context.check()
                    if processed >= context.limit:
                        return ChunkResult(False, checkpoint, processed)
                    end = min(next_boundary(zones, day), through)
                    finalize_evidence_rollups(space, through=end, start_at=day)
                    day, processed = end, processed + 1
                    checkpoint["day"] = day.isoformat()
            checkpoint = next_space
        remains = spaces.filter(pk__gte=checkpoint.get("space", 0)).exists()
        return ChunkResult(not remains, checkpoint if remains else {}, processed)
    except BudgetExpired:
        return ChunkResult(False, checkpoint, processed)
