"""The follow-up assignee's own notices: once when it is assigned, once the day before it is due.

persona-fx-workshop F12. Both go to the assignee only, as `maintenance` family events behind the
`safety.incidents` switch (notification_catalog_wiring). The reminder rides the shared reminder
sweeper, one occurrence per action and due date, so it needs no sent marker of its own. Bodies carry
the incident number and the due date: never a description or a name, as in `notify`. Delivery
re-checks that the follow-up is still open, still this person's, that they may still open the
incident, and that the register is on.
"""

from datetime import timedelta

from django.db.models import CharField, Value
from django.db.models.functions import Cast, Concat
from django.utils.formats import date_format
from django.utils.translation import gettext

from apps.accounts import rbac
from apps.core.ascii_int import ascii_int
from apps.hardware_requests.notifications_p2 import fanout, revision, safe_adapter
from apps.integrations.notification_links import local_link
from apps.integrations.notification_sources import NotificationSource, register_source
from apps.makerspaces.local_time import local_day_bounds, to_local
from apps.operations.reminder_consumer_queries import unfinished
from apps.operations.reminder_types import ReminderMessage, ReminderSource, ReminderSubject
from config.locale_resolution import override_for

from .models import Incident, IncidentAction

KIND = "maintenance.incident_action"
SOURCE_KEY = "maintenance.incident_actions"
ASSIGNED, DUE = "incident_action_assigned", "incident_action_due"
DUE_SOON = "due_soon"
LEAD = timedelta(days=1)


def is_open(action):
    return bool(action.done_at is None and action.assignee_id
                and action.incident.status in Incident.OPEN_STATUSES)


def _version(action, event):
    return revision(action.pk, event, action.assignee_id, action.due_date)


def copy(action, event):
    day = date_format(action.due_date, "DATE_FORMAT") if action.due_date else ""
    values = {"id": action.incident_id, "day": day}
    if event == DUE:
        return (gettext("Your safety follow-up is due soon"),
                gettext("Your follow-up on safety incident #%(id)s is due on %(day)s.") % values)
    text = (gettext("You were given a follow-up on safety incident #%(id)s. It is due on %(day)s.") if day
            else gettext("You were given a follow-up on safety incident #%(id)s.")) % values
    return gettext("A safety follow-up was assigned to you"), text


def _notify(action, event):
    if not is_open(action):
        return None
    space = action.incident.makerspace
    with override_for(user=action.assignee, makerspace=space):
        subject, text = copy(action, event)
    link = f"{local_link(space, 'admin', 'incidents')}?incident={action.incident_id}"
    return fanout(space=space, feature="maintenance", stream="maintenance", event=event, kind=KIND,
                  source=action.pk, version=_version(action, event), subject=action, owner=action.assignee,
                  own={"subject": subject, "text": text, "html": "", "link": link},
                  rooms=False, context={"incident_id": action.incident_id, "action_id": action.pk})


@safe_adapter
def notify_assigned(action):
    return _notify(action, ASSIGNED)


@safe_adapter
def notify_due(action):
    return _notify(action, DUE)


def eligible(envelope):
    from .scope import can_triage, incidents_on
    action = rbac.scope_notification_policy(
        IncidentAction.objects.all(), makerspace_id=envelope.makerspace_id, field="incident__makerspace_id",
    ).select_related("incident__makerspace", "assignee").filter(pk=envelope.source_id).first()
    return bool(action and envelope.audience == "requester" and envelope.event in (ASSIGNED, DUE)
                and is_open(action) and action.assignee_id == envelope.recipient_id
                and _version(action, envelope.event) == envelope.revision and incidents_on(envelope.makerspace)
                and can_triage(action.assignee, action.incident))


def _due_rows(space, today):
    return rbac.scope_for_scheduled_work(
        IncidentAction.objects.select_related("incident__makerspace", "assignee"),
        makerspace_id=space.pk, field="incident__makerspace_id",
    ).filter(done_at__isnull=True, assignee__isnull=False, incident__status__in=Incident.OPEN_STATUSES,
             due_date__gte=today, due_date__lte=today + LEAD)


def _remind_at(space, action):
    return local_day_bounds(space, action.due_date - LEAD)[0]


def _discover(space, now, limit, local_tz):
    rows = unfinished(_due_rows(space, to_local(space, now).date()), space, SOURCE_KEY, DUE_SOON,
                      Concat(Cast("pk", CharField()), Value(":"), Cast("due_date", CharField())))
    for action in rows.order_by("due_date", "pk")[:limit]:
        yield ReminderSubject(action.reminder_subject, DUE_SOON, _remind_at(space, action))


def _current(space, reminder, now):
    pk, _, day = reminder.subject.partition(":")
    pk = ascii_int(pk)
    if pk is None:
        return None
    action = _due_rows(space, to_local(space, now).date()).filter(pk=pk).first()
    return action if action is not None and action.due_date.isoformat() == day else None


def _build(space, reminder, now, local_tz):
    action = _current(space, reminder, now)
    if action is None or reminder.kind != DUE_SOON or _remind_at(space, action) != reminder.due_at:
        return None
    subject, text = copy(action, DUE)
    return ReminderMessage(title=subject, event=DUE, body=text)


def _dispatch(space, reminder, message, now, local_tz):
    action = _current(space, reminder, now)
    return notify_due(action) if action is not None else None


def register():
    register_source(KIND, NotificationSource(eligible))


#: The register is standalone (no parent module), so the source hangs off the always-on console.
SOURCE = ReminderSource(SOURCE_KEY, "staff_admin", _discover, _build, "safety.incidents", _dispatch)
