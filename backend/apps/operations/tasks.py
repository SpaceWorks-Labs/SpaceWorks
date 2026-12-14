import logging

from apps.operations.cloud_jobs import bounded
from celery import shared_task
from django.utils import timezone

from apps.makerspaces.models import Makerspace
from apps.makerspaces.servability import servable_queryset
from apps.operations.report_rollups import finalize_evidence_rollups, record_rollup_failure
from apps.operations.tasks_reminders import run_reminder_sweep_task  # noqa: F401
from apps.operations.tasks_platform import run_platform_problem_checks_task
from apps.operations.tasks_admissions import sweep_membership_admissions_task  # noqa: F401
from apps.operations.tasks_platform_overview import compute_platform_overview_task  # noqa: F401
from apps.operations.tasks_report_schedules import run_report_export_task  # noqa: F401
from apps.tenant_migration.gate_runtime import fanout_tenant_write

logger = logging.getLogger(__name__)


@shared_task(bind=True, max_retries=0)
def finalize_report_rollups_task(self):
    from apps.makerspaces.scheduled_scope import live_space_ids
    # Rollups feed reports: a space with reports off is skipped, and the cursor catches up
    # the missed days on the first run after reports come back on.
    spaces = servable_queryset(Makerspace.objects.filter(pk__in=live_space_ids("reports")))
    counts = {"skipped": 0, "spaces_failed": 0, "completed": 0}
    for makerspace in bounded.page(spaces.order_by("pk"), "rollup-spaces"):
        try:
            with fanout_tenant_write(makerspace.pk, operation="report_rollup", counts=counts) as admitted:
                if not admitted:
                    continue
                started_at = timezone.now()
                try:
                    finalize_evidence_rollups(makerspace)
                except Exception:
                    record_rollup_failure(makerspace, started_at)
                    raise
                counts["completed"] += 1
        except Exception:
            counts["spaces_failed"] += 1
            logger.exception("report_rollup_failed", extra={"makerspace_id": makerspace.pk})
    return counts
