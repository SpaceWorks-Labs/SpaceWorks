"""Automatic FIFO offers share the exact reviewed decision release service."""
import logging

from django.db import transaction
from django.db.models import Q
from django.db.models.functions import Coalesce
from django.http import Http404
from django.utils import timezone
from rest_framework.exceptions import APIException

from apps.presence.guard import MemberPresenceRequired, WaiverAcceptanceRequired

from .admission_feature import admission_enabled
from .admission_decisions import release_decision_locked
from .admission_models import HackathonApplication, AdmissionWaitlistSweep
from .admission_transactions import record
from .capacity_admission import occupancy
from .review_models import ApplicationDecision, ApplicationDecisionBatch


SKIPPABLE = ("review_coverage_required", "roster_changed", "invalid_transition", "decision_already_staged",
             "event_date_changed", "capacity_full", "host_waiver_required", "admission_mapping_conflict")

logger = logging.getLogger(__name__)


def promote_after_release(ctx, **options):
    """Promotion that follows a freed place. A refusal covering the whole event keeps that change."""
    try:
        with transaction.atomic():
            return promote_locked(ctx, **options)
    except (APIException, Http404):
        logger.warning("Waitlist promotion refused for event %s", ctx.event.pk, exc_info=True)
    return {"offered": 0, "skipped": []}


def waitlist_in_order(event):
    return HackathonApplication.objects.filter(event=event, state="waitlisted").annotate(
        queue_at=Coalesce("queue_position_at", "submitted_at"),
    ).order_by("queue_at", "pk")


def waiting_groups(applications):
    """One (first application, decision subject, people) per waiting group, in queue order."""
    seen = set()
    for app in applications:
        key = ("cohort", app.cohort_id) if app.cohort_id else ("application", app.pk)
        if key in seen:
            continue
        seen.add(key)
        subject = app.cohort if app.cohort_id else app
        yield app, subject, subject.applications.count() if app.cohort_id else 1


def offer_group_locked(ctx, app, subject, people, *, reason_code, batch=None):
    """Offer one waiting group, or return why it cannot be offered now.

    The savepoint keeps a refused group from undoing the others. With no ``batch`` the offer gets
    its own committed one.
    """
    selector = {"cohort": subject} if app.cohort_id else {"application": subject}
    available = occupancy(ctx.event, ctx.config)["offer_spots_left"]
    if ApplicationDecision.objects.filter(**selector, active_draft=True).exists():
        return "decision_already_staged"
    if available is not None and people > available:
        return "group_does_not_fit"
    try:
        with transaction.atomic():
            own = batch or ApplicationDecisionBatch.objects.create(event=ctx.event, actor=ctx.actor)
            decision = ApplicationDecision.objects.create(batch=own, **selector, outcome="offer",
                reason_code=reason_code, expected_subject_version=subject.version)
            release_decision_locked(ctx, decision)
            if batch is None:
                own.state, own.committed_at = "committed", timezone.now()
                own.save()
                record(ctx, "waitlist_promoted", own, people=people)
    except (MemberPresenceRequired, WaiverAcceptanceRequired):
        # A lapsed membership or waiver is not an APIException; uncaught it would undo the
        # whole sweep, expired offers included, on every run.
        return "no_longer_eligible"
    except APIException as exc:
        code = str(exc.detail.get("code", "")) if isinstance(exc.detail, dict) else ""
        if exc.status_code == 403:
            return "no_longer_eligible"
        if code in SKIPPABLE:
            return code
        raise
    return None


def skipped_group_locked(ctx, app, people, reason):
    """Record why a group kept its place in the queue."""
    waiting = max(0, int((timezone.now() - app.queue_at).total_seconds())) if app.queue_at else 0
    record(ctx, "waitlist_group_skipped", app, people=people, reason_code=reason, waiting_seconds=waiting)
    kind, pk = ("cohort", app.cohort_id) if app.cohort_id else ("application", app.pk)
    return {"subject_kind": kind, "subject_id": pk, "people": people, "reason": reason}


def promote_locked(ctx, *, exclude_application_ids=(), limit=100, restart=True):
    if (not ctx.config.enabled or not admission_enabled(ctx.event.makerspace)
            or ctx.event.status != "published" or timezone.now() >= ctx.event.ends_at):
        return {"offered": 0, "skipped": []}
    cursor, _ = AdmissionWaitlistSweep.objects.get_or_create(event=ctx.event)
    rows = waitlist_in_order(ctx.event).exclude(pk__in=exclude_application_ids)
    if not restart and cursor.last_application_id is not None:
        if cursor.last_queue_at is None:
            rows = rows.filter(queue_at__isnull=True, pk__gt=cursor.last_application_id)
        else:
            rows = rows.filter(Q(queue_at__gt=cursor.last_queue_at) | Q(queue_at__isnull=True)
                               | Q(queue_at=cursor.last_queue_at, pk__gt=cursor.last_application_id))
        if cursor.last_cohort_id is not None:
            rows = rows.exclude(cohort_id=cursor.last_cohort_id)
    limit = max(1, min(int(limit), 200))
    candidates = list(rows[:limit + 1])
    skipped, offered = [], 0
    for app, subject, people in waiting_groups(candidates[:limit]):
        reason = offer_group_locked(ctx, app, subject, people, reason_code="automatic_fifo")
        if reason:
            skipped.append(skipped_group_locked(ctx, app, people, reason))
        else:
            offered += people
    if len(candidates) > limit:
        last = candidates[limit - 1]
        cursor.last_queue_at, cursor.last_application_id, cursor.last_cohort_id = last.queue_at, last.pk, last.cohort_id
    else:
        cursor.last_queue_at = cursor.last_application_id = cursor.last_cohort_id = None
    cursor.version += 1
    cursor.save()
    return {"offered": offered, "skipped": skipped, "has_more": len(candidates) > limit}
