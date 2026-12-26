"""Stocktake policy snapshots and idempotent F1 scheduled session creation."""

from django.utils.translation import gettext
from datetime import date, timedelta

from django.db import transaction
from django.db.models import CharField, Exists, OuterRef, Q
from django.db.models.functions import Cast
from rest_framework.exceptions import ValidationError

from apps.core.lock_order import lock_makerspace, lock_makerspaces
from apps.accounts import rbac
from apps.audit.services import record
from apps.makerspaces.local_time import local_day_bounds, to_local
from apps.makerspaces.platform import feature_enabled
from .models_reminders import ReminderSchedule
from .models_stocktake_discipline import StocktakePolicy, StocktakeSchedule
from .reminder_types import ReminderMessage, ReminderSource, ReminderSubject


def session_policy(space, data, actor=None):
    if not feature_enabled(space, "stocktake.discipline"):
        if data.get("blind"):
            raise ValidationError({"blind": gettext("Stocktake discipline is disabled.")})
        return {"blind": False, "variance_threshold": None}
    rows = StocktakePolicy.objects.all()
    rows = rbac.scope_by_action(actor, rbac.Action.EDIT_INVENTORY, rows) if actor else (
        rbac.scope_for_scheduled_work(rows, makerspace_id=space.pk))
    policy = rows.filter(makerspace=space).first()
    return {"blind": data.get("blind", policy.blind_default if policy else False),
            "variance_threshold": policy.variance_threshold if policy else None}


def needs_approval(session):
    threshold = session.variance_threshold
    return threshold is None or session.lines.filter(
        Q(variance_quantity__gt=threshold) | Q(variance_quantity__lt=-threshold),
    ).exists()


def independent_approval_rows(rows, actor):
    """Ordinary sessions need manager approval. A threshold also requires a different approver."""
    from apps.audit.models import AuditLog
    from .models import StocktakeSession

    counted = rbac.scope_by_action(actor, rbac.Action.EDIT_INVENTORY, AuditLog.objects.all()).filter(
        makerspace_id=OuterRef("makerspace_id"), actor=actor, action="stocktake.line_counted",
        target_type=StocktakeSession._meta.label_lower, target_id=Cast(OuterRef("pk"), CharField()),
    )
    return rows.filter(Q(variance_threshold__isnull=True) | (~Q(started_by=actor) & ~Exists(counted)))


def approvable_stocktakes(actor, space):
    from .models import StocktakeSession

    rows = StocktakeSession.objects.filter(makerspace=space, status=StocktakeSession.Status.COMPLETED)
    if actor is None:
        return rows
    if not rbac.can(actor, rbac.Action.MANAGE_MAKERSPACE, space.pk):
        return rows.none()
    return independent_approval_rows(rbac.scope_by_action(actor, rbac.Action.EDIT_INVENTORY, rows), actor)


def schedules(space):
    return rbac.scope_for_scheduled_work(StocktakeSchedule.objects.all(),
                                         makerspace_id=space.pk).filter(is_active=True)


def discover(space, now, limit, local_tz):
    rows = list(schedules(space).filter(next_due__lte=to_local(space, now).date()).order_by("next_due", "pk")[:limit])
    subjects = {f"{row.pk}:{row.next_due}": row for row in rows}
    failed = set(ReminderSchedule.objects.filter(
        makerspace=space, source=SOURCE.key, subject__in=subjects, state=ReminderSchedule.State.FAILED,
    ).values_list("subject", flat=True))
    for subject, row in subjects.items():
        if subject in failed:
            _advance_failed_schedule(space, row.pk, row.next_due, now)
            continue
        yield ReminderSubject(subject, "count", local_day_bounds(space, row.next_due)[0])


def _advance_schedule(row, now):
    due = row.next_due
    today = to_local(row.makerspace, now).date()
    elapsed = max(0, (today - due).days)
    step = (elapsed // row.interval_days + 1) * row.interval_days if row.interval_days else 0
    if not 0 < step <= (date.max - due).days:
        row.is_active = False
        row.save(update_fields=["is_active"])
        record(None, "stocktake.schedule_skipped", makerspace=row.makerspace, target=row,
               meta={"reason": "invalid_schedule_interval", "due": due.isoformat()})
        return due
    row.next_due = due + timedelta(days=step)
    row.save(update_fields=["next_due"])
    return due


@transaction.atomic
def _advance_failed_schedule(space, pk, due, now):
    lock_makerspaces((space.pk,), role="write")
    row = schedules(space).select_for_update().filter(pk=pk, next_due=due).first()
    if row is not None:
        _advance_schedule(row, now)
        if row.is_active:
            record(None, "stocktake.schedule_skipped", makerspace=space, target=row,
                   meta={"reason": "prior_dispatch_failed", "due": due.isoformat(), "next_due": row.next_due.isoformat()})


def current(space, reminder, *, lock=False):
    pk, day = reminder.subject.split(":", 1)
    rows = schedules(space)
    return (rows.select_for_update() if lock else rows).filter(pk=pk, next_due=day).first()


def build(space, reminder, now, local_tz):
    row = current(space, reminder)
    return ReminderMessage(row.name, "stocktake.scheduled") if row else None


@transaction.atomic
def dispatch(space, reminder, message, now, local_tz):
    from .models import StocktakeSession
    from apps.notifications.emit import emit_notification
    from apps.integrations.notify import NotificationResult
    from apps.managed_hosting.extra_quotas import ExtraQuotaReached, check_extra_quota
    space = lock_makerspace(space.pk, role="write", no_key=True)
    row = current(space, reminder, lock=True)
    if row is None:
        return None
    # Calendar anchored, skipping missed intervals rather than opening many sessions.
    occurrence = _advance_schedule(row, now)
    if not row.is_active:
        return NotificationResult(scheduled=False)
    try:
        check_extra_quota(space, "stocktake_sessions_monthly")
    except ExtraQuotaReached as exc:
        from apps.audit.models import AuditLog
        from .scheduled_skip_notices import notify_stocktake_skipped
        # The occurrence before this one was skipped for the same limit: managers were told then.
        told = AuditLog.objects.filter(
            makerspace=space, action="stocktake.schedule_skipped", target_type="operations.stocktakeschedule",
            target_id=str(row.pk), meta__reason=exc.code, meta__next_due=occurrence.isoformat()).exists()
        if not told:
            notify_stocktake_skipped(space, row)
        record(None, "stocktake.schedule_skipped", makerspace=space, target=row,
               meta={"reason": exc.code, "due": occurrence.isoformat(), "next_due": row.next_due.isoformat()})
        return NotificationResult(scheduled=False)
    values = session_policy(space, {"blind": row.blind})
    session = StocktakeSession.objects.create(makerspace=space, container=row.container,
                                              notes=row.name, **values)
    record(None, "stocktake.scheduled", makerspace=space, target=session)
    from .notifications_p2_alerts import notify_stocktake, stocktake_intent
    notify_stocktake(session, "scheduled")
    emit_notification(space, title=message.title, event=message.event,
                      body=gettext("A scheduled stocktake is ready for counting."), level="info",
                      source_intent=stocktake_intent(session, "scheduled"))


SOURCE = ReminderSource("stocktake.scheduled", "stocktake", discover, build,
                        "stocktake.discipline", dispatch, requires_notifications=False)
