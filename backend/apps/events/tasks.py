import logging

from celery import shared_task
from django.utils import timezone

from apps.audit import services as audit
from apps.events.models import EventSeries
from apps.events.programme.commands import ProgrammeConflict
from apps.events.services_series import _materialize_locked
from apps.events.services_series_collaboration import lock_series_for_materialization
from apps.events.notifications import notify_series_lifecycle
from apps.operations.scheduled_skip_notices import is_limit_refusal, notify_series_blocked
from apps.events.notice_admission import run_admitted
from apps.makerspaces.guards import require_module
from apps.makerspaces.servability import servable_queryset
from apps.operations.cloud_jobs import bounded
from apps.space_controls.write_policy import fanout_context
from apps.tenant_migration.gate_errors import SourceMigrationGateClosed, SourceMigrationGateUnavailable


logger = logging.getLogger(__name__)
UNAVAILABLE_SERIES = (SourceMigrationGateClosed, SourceMigrationGateUnavailable, EventSeries.DoesNotExist)


@fanout_context("event_series_extension")
def extend_published_series():
    from apps.makerspaces.scheduled_scope import live_space_ids
    candidates = servable_queryset(
        EventSeries.objects.filter(
            status=EventSeries.Status.PUBLISHED,
            makerspace_id__in=live_space_ids("events"),
        ),
        relation="makerspace",
    ).order_by("pk").values_list("pk", "makerspace_id")
    for series_id, makerspace_id in bounded.page(candidates, "event-series"):
        try:
            _extend_series(series_id, makerspace_id)
        except UNAVAILABLE_SERIES:
            continue
        except Exception as exc:  # noqa: BLE001 - keep sweeping after a per-series error
            if _scope_changed(exc):
                # The published row remains eligible on the next sweep.
                logger.warning("event_series_extension_deferred",
                               extra={"series_id": series_id, "error_code": "scope_changed"})
            else:
                logger.exception("event series failure recording failed", extra={"series_id": series_id})


def _scope_changed(exc):
    return isinstance(exc, ProgrammeConflict) and str(exc.detail.get("code")) == "scope_changed"


def _extend_series(series_id, makerspace_id):
    try:
        now = timezone.now()
        with lock_series_for_materialization(series_id, makerspace_id, now=now) as series:
            if series.status != EventSeries.Status.PUBLISHED:
                return
            series.makerspace = require_module(makerspace_id, "events")
            created = _materialize_locked(series, actor=None, now=now)
            if created:
                audit.record(
                    None, "event.series_extended", makerspace=series.makerspace,
                    target=series, meta={"created_ids": [row.pk for row in created]},
                )
    except UNAVAILABLE_SERIES:
        raise
    except Exception as exc:  # noqa: BLE001 - record legacy generation errors under fresh admission
        if _scope_changed(exc):
            raise
        code = str(getattr(exc, "default_code", exc.__class__.__name__))[:64]
        logger.exception("event series extension failed", extra={"series_id": series_id})
        with lock_series_for_materialization(series_id, makerspace_id, now=None) as series:
            if series.status != EventSeries.Status.PUBLISHED:
                return
            told = series.last_generation_error_code == code  # cleared again by a successful run
            series.last_generation_error_code = code
            series.save(update_fields=("last_generation_error_code", "updated_at"))
            audit.record(
                None, "event.series_generation_failed", makerspace=series.makerspace,
                target=series, meta={"error_code": code},
            )
            if told:
                return
            if is_limit_refusal(exc):
                notify_series_blocked(series.makerspace, series)
            run_admitted(series, lambda: notify_series_lifecycle(series, "series_generation_failed"))


@shared_task
def extend_event_series_task():
    extend_published_series()


# Registered here so the worker knows the campaign channel fan-out task.
from apps.events.broadcast_channels import event_broadcast_channels  # noqa: E402,F401
from apps.events.tasks_programme import sweep_admission_deadlines_task  # noqa: E402,F401
from apps.events.tasks_contributions import sweep_contributor_maintenance_task  # noqa: E402,F401
from apps.events.certificates.tasks import process_batch, render_one, resume_batches, resume_certificates  # noqa: E402,F401
from apps.events.programme.broadcast_schedule import resume_scheduled_broadcasts  # noqa: E402,F401
from apps.events.tasks_assets import (  # noqa: E402,F401
    sweep_asset_work_task, sweep_asset_deadlines_task, sweep_asset_retention_task,
    reconcile_asset_obligations_task,
)
from apps.events.tasks_recovery import sweep_judging_notices_task, sweep_print_cleanup_task  # noqa: E402,F401
from apps.events.reminders_payments import sweep_order_checkouts_task  # noqa: E402,F401  (lane L6)
from apps.events.tasks_invites import send_invite_updates_task  # noqa: E402,F401  (lane L6)
from apps.events.tasks_attendance import send_attendance_round_task  # noqa: E402,F401  (lane L21a)
