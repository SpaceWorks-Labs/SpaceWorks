import logging

from django.db import transaction
from django.utils import timezone
from django.core.management.base import BaseCommand, CommandError
from django.utils.dateparse import parse_datetime
from rest_framework.exceptions import ValidationError

from apps.audit import services as audit
from apps.makerspaces.models import Makerspace
from apps.makerspaces.scheduled_scope import live_space_ids
from apps.makerspaces.servability import servable_queryset
from apps.operations.cloud_quotas.operator import require_operator
from apps.operations.report_rollups import finalize_evidence_rollups, record_rollup_failure
from apps.tenant_migration.gate_runtime import fanout_tenant_write

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Backfill append-only report rollups in resumable tenant/day partitions."

    def add_arguments(self, parser):
        parser.add_argument("--operator-id", type=int, required=True)
        parser.add_argument("--makerspace", type=int)
        parser.add_argument("--start")
        parser.add_argument("--through")

    def handle(self, *args, **options):
        start = _datetime(options.get("start"), "start")
        through = _datetime(options.get("through"), "through")
        from apps.accounts.models import User
        try:
            actor = require_operator(User.objects.get(pk=options["operator_id"]))
        except (User.DoesNotExist, ValueError, ValidationError):
            raise CommandError("A live platform operator is required.") from None
        queryset = servable_queryset(Makerspace.objects.filter(pk__in=live_space_ids("reports"))).order_by("id")
        if options.get("makerspace"):
            queryset = queryset.filter(pk=options["makerspace"])
        failures = 0
        counts = {"skipped": 0}
        for makerspace in queryset.iterator(chunk_size=50):
            try:
                with fanout_tenant_write(makerspace.pk, operation="report_rollup", counts=counts) as admitted:
                    if not admitted:
                        continue
                    started_at = timezone.now()
                    try:
                        with transaction.atomic():
                            changed = finalize_evidence_rollups(makerspace, start_at=start, through=through, actor=actor)
                            audit.record(actor, "report.rollup_backfill_completed", makerspace=makerspace, meta={
                                "source_module": "evidence_uploads", "report_key": "evidence-compliance",
                                "start": start.isoformat() if start else None,
                                "through": through.isoformat() if through else None,
                                "row_count": changed,
                            })
                    except Exception:
                        record_rollup_failure(makerspace, started_at)
                        raise
            except Exception as exc:
                failures += 1
                logger.error("report_rollup_backfill_failed", extra={
                    "makerspace_id": makerspace.pk, "error_type": type(exc).__name__,
                })
            else:
                self.stdout.write(f"{makerspace.id}: appended {changed} rollup revisions")
        if failures:
            raise CommandError(f"Backfill failed for {failures} makerspace(s).")


def _datetime(value, label):
    if not value:
        return None
    parsed = parse_datetime(value)
    if parsed is None:
        raise CommandError(f"--{label} must be an ISO-8601 timestamp.")
    return parsed
