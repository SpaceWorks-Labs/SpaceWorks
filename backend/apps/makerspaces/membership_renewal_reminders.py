"""F1 renewal work and deduplicated local-calendar reminder steps."""
from django.utils.translation import gettext
from datetime import timedelta

from django.db import transaction
from django.db.models import Exists, F, OuterRef, Q

from apps.accounts import rbac
from apps.makerspaces.local_time import local_day_bounds, to_local
from apps.makerspaces.models import MembershipTerm
from apps.makerspaces.platform import feature_enabled
from apps.makerspaces.membership_renewals import grace_end, run_membership_renewals
from apps.operations.models_reminders import ReminderSchedule
from apps.operations.reminder_types import ReminderMessage, ReminderSource, ReminderSubject

SOURCE = "membership.renewal"
# A lapse notice is news only for so long; what is still owed is reminded by the payment reminders.
LAPSE_TIMELY = timedelta(days=30)


def _schedules(space):
    return rbac.scope_for_scheduled_work(ReminderSchedule.objects.all(), makerspace_id=space.pk)


def _group_eligible(space):
    """Memberships a renewal reminder may target (FEAT-GROUPINGS smart-group seam, via the messaging router)."""
    from apps.integrations.reminder_routing import eligible_memberships
    return eligible_memberships(space, "renewal_due")


def _terms(space):
    return rbac.scope_for_scheduled_work(
        MembershipTerm.objects.select_related("plan", "membership__makerspace", "membership__user"),
        makerspace_id=space.pk, field="membership__makerspace_id",
    ).filter(membership__status="active", membership__renewal_cancelled_at__isnull=True,
             plan__auto_renew=True, status__in=("active", "expired"), next_term__isnull=True,
             membership__user__is_active=True, membership__user__access_status="active",
             membership__in=_group_eligible(space)).exclude(created_at__gte=F("ends_at"))  # over before it was stored


def _steps(space, term):
    expiry = to_local(space, term.ends_at).date()
    days = sorted({*[-day for day in term.plan.reminder_days_before], 0,
                   *term.plan.reminder_days_after})
    steps = [(f"day:{day}", local_day_bounds(space, expiry + timedelta(days=day))[0]) for day in days]
    if grace_end(term) > term.ends_at:
        steps.append(("grace_started", term.ends_at))
    # Lapse is an exact grace boundary, rather than midnight before grace finishes.
    steps.append(("lapsed", grace_end(term)))
    return steps


def discover(space, now, limit, local_tz):
    run_membership_renewals(now=now, limit=limit, makerspace_id=space.pk)
    if not feature_enabled(space, "membership.lifecycle_mail"):
        return
    complete = _schedules(space).filter(source=SOURCE, kind="lapsed")
    # Lapse is scheduled last: its existence proves discovery finished this subject.
    # Bound inspected subjects too, so completed histories cannot cause empty scans.
    from django.db.models.functions import Cast
    from django.db.models import CharField
    terms = _terms(space).annotate(subject_key=Cast("pk", CharField()))
    complete = complete.filter(subject=OuterRef("subject_key"))
    terms = terms.annotate(complete_schedule=Exists(complete)).filter(complete_schedule=False)
    for term in terms.order_by("ends_at", "pk")[:limit]:
        planned = dict(_steps(space, term))
        # A pending step of an earlier end date is planned again, which moves it.
        finished = {kind for kind, due, state in _schedules(space).filter(source=SOURCE, subject=str(term.pk))
                    .values_list("kind", "due_at", "state") if state != "pending" or due == planned.get(kind)}
        for kind, at in planned.items():
            if kind not in finished:
                yield ReminderSubject(str(term.pk), kind, at)


def _current(space, reminder, now):
    if not feature_enabled(space, "membership.lifecycle_mail") or not reminder.subject.isdecimal():
        return None
    term = _terms(space).filter(pk=int(reminder.subject)).first()
    if term is None or (reminder.kind, reminder.due_at) not in _steps(space, term):
        return None
    # After a pause several steps are due together: only the latest one is sent (decision 2398).
    rank = {"grace_started": 1, "lapsed": 2}
    elapsed = [(at, rank.get(kind, 0), kind) for kind, at in _steps(space, term) if at <= now]
    if not elapsed or max(elapsed)[::2] != (reminder.due_at, reminder.kind):
        return None
    if reminder.kind == "lapsed" and now >= reminder.due_at + LAPSE_TIMELY:
        return None
    if reminder.kind.startswith("day:-") and to_local(space, now).date() != to_local(space, reminder.due_at).date():
        return None
    return term


def _forget_if_end_moved(space, reminder):
    """A pause, an extension or a correction moved the term's end: its steps are planned afresh, so
    the member hears about the new date. Every path that moves an end is met here."""
    term = _terms(space).filter(pk=int(reminder.subject)).first() if reminder.subject.isdecimal() else None
    if term is None or dict(_steps(space, term)).get(reminder.kind) in (None, reminder.due_at):
        return
    _schedules(space).filter(source__in=(SOURCE, "membership.grace_ending"), subject=reminder.subject).filter(
        Q(state__in=("pending", "completed", "failed")) | Q(pk=reminder.pk)).delete()


def build(space, reminder, now, local_tz):
    term = _current(space, reminder, now)
    if term is None:
        _forget_if_end_moved(space, reminder)
        return None
    event = "lapsed" if reminder.kind == "lapsed" else "renewal_due"
    if reminder.kind == "grace_started":
        event = "grace_started"
    return ReminderMessage(title=gettext("Membership renewal"), event=event)


@transaction.atomic
def dispatch(space, reminder, message, now, local_tz):
    from apps.makerspaces.membership_renewal_notifications import notify_term
    term = _current(space, reminder, now)
    if term:
        result = notify_term(term, message.event, reminder=reminder)
        from apps.operations.notifications_p2 import finish_reminder
        finish_reminder(space, reminder, now, result)
        return result


MEMBERSHIP_RENEWAL_SOURCE = ReminderSource(
    key=SOURCE, module="membership", feature="membership.auto_renew",
    discover=discover, build=build, dispatch=dispatch,
)
