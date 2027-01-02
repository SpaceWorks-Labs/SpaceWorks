"""RSVP deadlines have their own canonical identity, even with no stage forms."""
from django.utils.translation import gettext
from datetime import timedelta
from django.utils import timezone
from apps.events.hackathons.admission_feature import admission_enabled
from apps.events.hackathons.admission_models import HackathonApplication
from apps.integrations.notification_sources import NotificationSource
from apps.integrations.notification_outbox import emit
from apps.integrations.notify import NotificationResult
from apps.operations.reminder_types import ReminderSource, ReminderSubject, ReminderMessage
from apps.makerspaces.platform import module_enabled
from apps.makerspaces.servability import is_servable
from apps.integrations.recipients_owners import eligible_owner
from .command_values import canonical_utc, rsvp_identity as identity
from .reminder_discovery import undiscovered
from django.db.models import Value, CharField
from django.db.models.functions import Cast, Concat


def discover(space, now, limit, local_tz):
    if not admission_enabled(space):
        return
    rows = HackathonApplication.objects.filter(event__makerspace=space, state="offered",
        event__hackathon_config__enabled=True,
        event__status__in=("published", "completed"), rsvp_due_at__gt=now,
        rsvp_due_at__lte=now + timedelta(days=1))
    rows = undiscovered(rows, space=space, source="events.rsvp_deadline", prefix=Concat(Value("application:"),
        Cast("pk", CharField()), Value(":offer:"), Cast("decision_revision", CharField()), Value(":due:")),
        due_field="rsvp_due_at").order_by("rsvp_due_at", "pk")
    for row in rows[:min(limit, 100)]:
        yield ReminderSubject(identity(row), "rsvp", row.rsvp_due_at, (-86400,))


def resolve(space, schedule, now):
    parts = schedule.subject.split(":", 2)
    if len(parts) != 3 or parts[0] != "application" or not parts[1].isdecimal() or len(parts[1]) > 19:
        return None
    row = HackathonApplication.objects.select_related("event__makerspace", "member").filter(
        pk=int(parts[1]), event__makerspace=space, event__hackathon_config__enabled=True,
        event__status__in=("published", "completed"), state="offered", rsvp_due_at__gt=now).first()
    if row and admission_enabled(row.event.makerspace) and identity(row) == schedule.subject and row.rsvp_due_at == schedule.due_at:
        return row
    return None


def build(space, schedule, now, local_tz):
    return ReminderMessage("Your event RSVP is due", "rsvp_reminder") if resolve(space, schedule, now) else None


def dispatch(space, schedule, message, now, local_tz):
    row = resolve(space, schedule, timezone.now())
    if row is None or not eligible_owner(space, row.member_id):
        return NotificationResult(False)
    emit(makerspace=space, recipient=row.member, feature="events", stream="events", event="rsvp_reminder",
        audience="member", dedup_key=f"event-rsvp:{schedule.pk}", source_kind="events.rsvp_deadline",
        source_id=str(row.pk), revision=str(row.decision_revision), subject=row,
        context={"rsvp_due_at": canonical_utc(row.rsvp_due_at)},
        rendered=lambda: {"subject": gettext("Your event RSVP is due"), "text": gettext("Sign in to respond to your current offer."),
                  "link": f"/member/events/{row.event_id}"})
    return NotificationResult(True, {"envelope": 1})


def eligible(envelope):
    row = HackathonApplication.objects.select_related("event__makerspace").filter(pk=envelope.source_id,
        event__makerspace_id=envelope.makerspace_id, event__hackathon_config__enabled=True,
        event__status__in=("published", "completed"), member_id=envelope.recipient_id, state="offered").first()
    return bool(row and row.rsvp_due_at and timezone.now() < row.rsvp_due_at
        and is_servable(row.event.makerspace) and module_enabled(row.event.makerspace, "events")
        and eligible_owner(row.event.makerspace, row.member_id)
        and admission_enabled(row.event.makerspace) and canonical_utc(row.rsvp_due_at) == envelope.context.get("rsvp_due_at")
        and str(row.decision_revision) == envelope.revision)


RSVP_REMINDER_SOURCE = ReminderSource("events.rsvp_deadline", "events", discover, build, dispatch=dispatch)
RSVP_NOTICE_SOURCE = NotificationSource(eligible)
