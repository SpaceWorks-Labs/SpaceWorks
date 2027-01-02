"""GitHub first-commit flag job (G10, #8): information for judges, never a verdict.

For every hackathon in a space with `events.submission_integrity` on, each submission
snapshot taken after kickoff (submissions open, else the event start) is checked once:
its GitHub repository links are asked for a commit dated before kickoff. A hit records an
informational `SubmissionIntegrityFlag`; nothing else changes -- no state, no triage, no
eligibility, no visibility. GitHub failures fail safe: no flag, the attempt is logged and
retried up to three times an hour apart, then left `unavailable`.
"""

import logging
from datetime import timedelta

from celery import shared_task
from django.db import transaction
from django.db.models.functions import Coalesce
from django.utils import timezone

from apps.core.lock_order import lock_makerspace
from apps.makerspaces.platform import feature_enabled
from apps.makerspaces.servability import servable_queryset
from apps.operations.cloud_jobs import bounded
from apps.separability.registry import runtime_active
from apps.operations.sweep_isolation import note_failure

logger = logging.getLogger(__name__)
FEATURE = "events.submission_integrity"
MAX_ATTEMPTS = 3
BATCH = 20


def kickoff(event):
    config = getattr(event, "hackathon_config", None)
    return (config.submission_opens_at if config and config.submission_opens_at else None) or event.starts_at


def enqueue_checks(space, now):
    from apps.events.models_r2_l2 import SubmissionIntegrityCheck
    from .models_projects import SubmissionSnapshot
    rows = (SubmissionSnapshot.objects.filter(submission__event__makerspace=space, integrity_check__isnull=True,
                                              submission__event__hackathon_config__enabled=True)
            .alias(kickoff_at=Coalesce("submission__event__hackathon_config__submission_opens_at",
                                       "submission__event__starts_at"))
            .filter(kickoff_at__lte=now).order_by("pk"))
    created = 0
    found = list(rows.values_list("pk", "submission__event_id")[:200])
    if not found:
        return created
    with transaction.atomic():
        lock_makerspace(space.pk, role="write", no_key=True)  # refuses a space that stopped taking writes
        for snapshot_id, event_id in found:
            _, inserted = SubmissionIntegrityCheck.objects.get_or_create(snapshot_id=snapshot_id, defaults={
                "event_id": event_id, "makerspace": space, "next_attempt_at": now})
            created += inserted
    return created


def _evidence(snapshot, event):
    from .integrity import check_github
    from .integrity_http import GitHubHttp
    links = list(snapshot.link_refs.filter(kind="repo", provider="github").order_by("pk")[:3])
    if not links:
        return "no_repository", None
    for link in links:
        integrity_event(event.pk)
        evidence = check_github(repo_url=link.url, kickoff=kickoff(event), enabled=True, http=GitHubHttp())
        if evidence is not None:
            return "flagged", evidence
    return "clear", None


def integrity_event(event_id):
    """Read live switches again after I/O and under the persistence locks."""
    from apps.events.models import Event
    from apps.makerspaces.guards import require_feature, require_module
    event = Event.objects.select_related("makerspace").get(pk=event_id)
    require_module(event.makerspace, "events")
    require_feature(event.makerspace, "events.hackathons")
    require_feature(event.makerspace, FEATURE)
    return event


def run_check(check, now=None):
    """Network first, outside locks; then one short write under the event boundary."""
    from apps.events.services_write_boundary import write_boundary
    from apps.events.models_r2_l2 import SubmissionIntegrityCheck
    from .errors import SubmissionError
    from .integrity import record_flag_locked
    from .pii import prepare_documents
    now = now or timezone.now()
    current = SubmissionIntegrityCheck.objects.get(pk=check.pk)
    if current.state != "pending" or current.next_attempt_at > now:
        return current.state
    snapshot, event = check.snapshot, check.event
    from apps.events.models import Event
    event = Event.objects.select_related("makerspace").get(pk=event.pk)
    from .boundary_runtime import ProgrammeBoundary
    ProgrammeBoundary().preflight(actor=None, event_id=event.pk, team_id=snapshot.submission.team_id,
                                  action="asset_worker")
    from apps.makerspaces.guards import require_feature
    require_feature(event.makerspace, FEATURE)
    try:
        state, evidence = _evidence(snapshot, event)
    except SubmissionError as exc:
        logger.warning("submission_integrity_check_failed", extra={"check_id": check.pk, "code": str(exc)})
        state, evidence = "unavailable", None
    from apps.makerspaces.guards import SurfaceOff
    try:
        event = integrity_event(event.pk)
    except SurfaceOff:
        return None
    from apps.events.services_capabilities import admit_capabilities
    admit_capabilities(event, "submissions.integrity_jobs.run_check", revalidate=lambda fresh: integrity_event(fresh.pk))
    with prepare_documents(event.pk), write_boundary(event, lock_only_tenants=(),
        pii_tenants=(event.makerspace_id,), write_tenants=(event.makerspace_id,),
        command="submissions.integrity_jobs.run_check"):
        event = integrity_event(event.pk)
        row = SubmissionIntegrityCheck.objects.select_for_update().get(pk=check.pk)
        if row.state != "pending" or row.next_attempt_at > now:
            return row.state
        row.attempts += 1
        row.checked_at = now
        if state == "unavailable" and row.attempts < MAX_ATTEMPTS:
            row.state, row.next_attempt_at = "pending", now + timedelta(hours=1)
        else:
            row.state = state
        row.save(update_fields=["attempts", "checked_at", "state", "next_attempt_at"])
        if evidence is not None:
            record_flag_locked(actor=None, event=event, snapshot=snapshot, evidence=evidence)
    return row.state


def sweep_space(space, now=None):
    from apps.events.models_r2_l2 import SubmissionIntegrityCheck
    from apps.makerspaces.models import Makerspace
    space = Makerspace.objects.get(pk=space.pk)
    now = now or timezone.now()
    if not (feature_enabled(space, FEATURE) and feature_enabled(space, "events.hackathons")):
        return 0
    enqueue_checks(space, now)
    due = (SubmissionIntegrityCheck.objects.filter(makerspace=space, state="pending", next_attempt_at__lte=now)
           .select_related("snapshot", "event__hackathon_config", "event__makerspace").order_by("next_attempt_at", "pk")[:BATCH])
    done = 0
    for check in due:
        from apps.makerspaces.guards import SurfaceOff
        try:
            integrity_event(check.event_id)
        except SurfaceOff:
            return done
        try:
            if run_check(check, now) is not None:
                done += 1
        except Exception as exc:
            note_failure("events.sweep_space", exc)
            logger.exception("submission_integrity_check_crashed", extra={"check_id": check.pk})
    space = Makerspace.objects.get(pk=space.pk)
    if not (feature_enabled(space, FEATURE) and feature_enabled(space, "events.hackathons")):
        return done
    from .stage_integrity import sweep_after_deadline  # #180 S14: the per-stage push signal.
    return done + sweep_after_deadline(space, now)


@shared_task
def sweep_integrity_checks_task():
    counts = {"checked": 0, "failed": 0, "skipped": 0}
    if not runtime_active("events"):
        return counts
    from apps.tenant_migration.gate_runtime import fanout_tenant_write
    from apps.makerspaces.scheduled_scope import live_space_ids
    spaces = servable_queryset().filter(pk__in=live_space_ids(FEATURE)).order_by("pk")
    for space in bounded.page(spaces, "event-integrity-spaces"):
        with fanout_tenant_write(space.pk, operation="event_submission_integrity", counts=counts) as allowed:
            if not allowed:
                continue
            try:
                counts["checked"] += sweep_space(space)
            except Exception:
                counts["failed"] += 1
                logger.exception("submission_integrity_sweep_failed", extra={"makerspace_id": space.pk})
    return counts
