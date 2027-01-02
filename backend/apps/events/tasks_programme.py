"""Bounded, recoverable admission maintenance; domain services own transitions."""

import logging

from celery import shared_task

from apps.makerspaces.servability import servable_queryset
from apps.separability.registry import runtime_active
from apps.tenant_migration.gate_errors import SourceMigrationGateClosed
from apps.operations.cloud_jobs import bounded
from apps.operations.sweep_isolation import note_failure

logger = logging.getLogger(__name__)


def _close_offers(config, freeze, renew, expire):
    """Freeze, renew and expire, each on its own. Any failure reaches the operators (with a cooldown)."""
    from apps.integrations.operation_failure_policy import safely
    failed = set()

    def run(name, step, **options):
        try:
            step(event_id=config.event_id, **options)
        except SourceMigrationGateClosed:
            raise  # a space being moved is not a failure: the sweep skips the event
        except Exception:
            logger.exception("programme offer %s failed", name, extra={"event_id": config.event_id})
            failed.add(name)

    run("freeze", freeze, limit=100)
    run("renewal", renew)  # decision 2316, before anything expires
    run("expiry", expire, limit=100, **({"keep_missed": True} if "renewal" in failed else {}))
    alert = {"integration": "events.admission_sweep", "kind": f"offer_expiry:{config.event_id}",
             "event": "event_offer_expiry_failed"}
    if failed:
        safely(**alert, about_space=config.event.makerspace_id, cause="offer_expiry_failed")
    else:
        safely(**alert, recovered=True)


@shared_task
def sweep_admission_deadlines_task():
    """Retries are safe: each service rechecks state/deadline under the event lock."""
    if not runtime_active("events"):
        return 0
    from .hackathons.admission_models import HackathonConfig
    from .hackathons.admission_maintenance import (
        expire_due, freeze_closed_applications, renew_missed_offers, resume_waitlist,
    )
    from .hackathons.admission_transactions import admission_enabled

    from apps.makerspaces.scheduled_scope import live_space_ids
    configs = servable_queryset(HackathonConfig.objects.filter(
        # Applications use the same engine as hackathons, so either switch needs the sweep.
        enabled=True, event__makerspace_id__in=live_space_ids("events.hackathons|events.applications"),
    ), relation="event__makerspace").select_related("event__makerspace").order_by("event_id")
    processed = 0
    for config in bounded.page(configs, "event-admission-configs"):
        if not admission_enabled(config.event.makerspace):
            continue
        try:
            # Each call establishes its own source/fence/domain boundary. No broker
            # or provider I/O runs while the domain transaction holds row locks.
            _close_offers(config, freeze_closed_applications, renew_missed_offers, expire_due)
            resume_waitlist(event_id=config.event_id)
            processed += 1
        except SourceMigrationGateClosed:  # no alert, and an open one stays open
            logger.info("programme sweep skipped a closed source gate", extra={"event_id": config.event_id})
        except Exception as exc:  # One frozen/unavailable tenant must not stop the sweep.
            note_failure("events.sweep_admission_deadlines_task", exc)
            logger.exception("programme admission sweep failed", extra={"event_id": config.event_id})
    return processed
