"""Recover committed contributor work without relying on broker enqueue success."""
import logging

from celery import shared_task
from django.utils import timezone

from apps.makerspaces.models import Makerspace
from apps.makerspaces.platform import feature_enabled
from apps.makerspaces.servability import servable_queryset
from apps.separability.registry import runtime_active
from apps.tenant_migration.gate_runtime import fanout_tenant_write
from apps.events.tasks_sweeps import batch
from apps.operations.cloud_jobs import bounded, rotation

logger = logging.getLogger(__name__)


def _attempt(callback, counts, *, counted=False, **kwargs):
    """Run one step; a `counted` step covers a whole space and returns how many rows it worked on."""
    try:
        done = callback(**kwargs)
        counts["processed"] += done if counted else 1
    except Exception:
        counts["failed"] += 1
        logger.exception("event_contributor_maintenance_failed", extra={
            "callback": callback.__name__, "identity": kwargs,
        })


def maintain_tenant(space, counts):
    from .contributions.models_notices import EventContributorNotice
    from .contributions.notifications import deliver_one as contribution, candidates as contribution_candidates
    from .mentoring.help_expiry import expire
    from .mentoring.models_queue import EventHelpRequest
    from .mentoring.models_rounds import MentorNotificationIntent
    from .mentoring.notifications import deliver_one as help_notice, escalate, candidates as help_candidates

    from .transfer_resend import resend_unsent_offers

    now = timezone.now()
    _attempt(resend_unsent_offers, counts, counted=True, space=space)
    # Expiry removes authority even after a feature is disabled. The domain
    # service rechecks the event/module and owns all audit/lease transitions.
    event_ids = EventHelpRequest.objects.filter(makerspace=space,
        state__in=("open", "claimed")).order_by("event_id").values_list("event_id", flat=True).distinct()
    for event_id in bounded.items(event_ids.iterator(chunk_size=100)):
        _attempt(expire, counts, event_id=event_id, limit=100)
        if feature_enabled(space, "events.mentoring"):
            _attempt(escalate, counts, event_id=event_id)
    for model, callback, candidates in ((EventContributorNotice, contribution, contribution_candidates),
                                      (MentorNotificationIntent, help_notice, help_candidates)):
        rows = candidates(model.objects.filter(makerspace=space)).filter(delivered_at__isnull=True,
            available_at__lte=now, attempts__lt=15)
        # In turn: a notice refused before its claim (a partner space of its event is locked) keeps its attempts.
        for notice_id in bounded.items(rotation.take(rows, f"{model._meta.model_name}:{space.pk}", batch(100))):
            _attempt(callback, counts, **{"notice_id" if model is EventContributorNotice else "intent_id": notice_id})


@shared_task
def sweep_contributor_maintenance_task():
    counts = {"processed": 0, "failed": 0, "skipped": 0}
    if not runtime_active("events"):
        return counts
    from apps.makerspaces.scheduled_scope import live_space_ids
    from apps.operations.sweep_isolation import keep_going
    spaces = servable_queryset(Makerspace.objects.filter(pk__in=live_space_ids("events")))
    for space in bounded.page(spaces.order_by("pk"), "event-contributor-spaces"):
        with (keep_going("event_contributor_maintenance", makerspace_id=space.pk),
              fanout_tenant_write(space.pk, operation="event_contributor_maintenance", counts=counts) as allowed):
            if not allowed:
                continue
            maintain_tenant(space, counts)
    return counts
