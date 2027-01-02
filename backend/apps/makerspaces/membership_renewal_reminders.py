"""F1 renewal work and deduplicated local-calendar reminder steps."""
from django.utils.translation import gettext
from datetime import timedelta

from django.db import transaction
from django.db.models import F, Q

from apps.accounts import rbac
from apps.makerspaces.local_time import local_day_bounds, to_local
from apps.makerspaces.models import MembershipTerm
from apps.makerspaces.platform import feature_enabled
from apps.makerspaces.membership_renewals import grace_end, run_membership_renewals
from apps.operations.models_reminders import ReminderSchedule
from apps.operations.reminder_services import release_claim
from apps.operations.reminder_types import ReminderMessage, ReminderSource, ReminderSubject

SOURCE = "membership.renewal"
# A step is news only for so long; what is still owed is reminded by the payment reminders.
LAPSE_TIMELY = timedelta(days=30)
# Rule (also for the grace nudge): each pass asks today's truth for the ONE step due now. A step is
# done only when it was handed to the sender or has gone out of date; while it merely waits (quiet
# hours, module off, member not reachable) its claim is given back. The key is (term, end date it
# speaks about, step), so a moved end is new by itself and nothing is deleted or planned ahead.
RETRY = timedelta(minutes=15)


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


# Their text speaks about the end including grace, so more grace is a new, later round.
GRACE_KINDS = ("grace_started", "lapsed", "grace_ending")


def _key(space, term, kind=""):
    end = grace_end(term) if kind in GRACE_KINDS else term.ends_at
    return f"{term.pk}:{to_local(space, end).date().isoformat()}"


def _term_pk(subject):
    head = subject.partition(":")[0]
    return int(head) if head.isdecimal() else None


def _speaks_about(space, term, subject, due_at, kind, at):
    """Whether a row is this step of the term's present end. Rows from before the date was in the
    key (a bare term id) are matched by the moment they were planned for."""
    if ":" in subject:
        return subject == _key(space, term, kind)
    return due_at == at or (kind == "lapsed" and due_at >= at)


def _due_now(space, term, now):
    """The one step due at `now` as (kind, at): the latest elapsed, unless it has gone out of date."""
    rank = {"grace_started": 1, "lapsed": 2}
    elapsed = [(at, rank.get(kind, 0), kind) for kind, at in _steps(space, term) if at <= now]
    if not elapsed:
        return None
    at, _, kind = max(elapsed)
    if now >= at + LAPSE_TIMELY:
        return None
    if kind.startswith("day:-") and to_local(space, now).date() != to_local(space, at).date():
        return None
    return kind, at


def discover(space, now, limit, local_tz):
    run_membership_renewals(now=now, limit=limit, makerspace_id=space.pk)
    if not feature_enabled(space, "membership.lifecycle_mail"):
        return
    taken = 0
    for term in _terms(space).order_by("ends_at", "pk").iterator(chunk_size=100):
        if taken >= limit:
            break
        due = _due_now(space, term, now)
        if due is None:
            continue
        kind, at = due
        rows = _schedules(space).filter(Q(subject=str(term.pk)) | Q(subject=_key(space, term, kind)),
                                        source=SOURCE, kind=kind).values_list("subject", "due_at")
        if any(_speaks_about(space, term, subject, due_at, kind, at) for subject, due_at in rows):
            continue
        taken += 1
        yield ReminderSubject(_key(space, term, kind), kind, at)


def _current(space, reminder, now):
    pk = _term_pk(reminder.subject)
    if pk is None or not feature_enabled(space, "membership.lifecycle_mail"):
        return None
    term = _terms(space).filter(pk=pk).first()
    due = _due_now(space, term, now) if term else None
    if due is None or due[0] != reminder.kind or not _speaks_about(
            space, term, reminder.subject, reminder.due_at, *due):
        return None
    return term


def _wait_until(space, reminder, now):
    """When to ask again for a step that only waits; None when it is finished or out of date."""
    pk = _term_pk(reminder.subject)
    if pk is None or now >= reminder.due_at + LAPSE_TIMELY:
        return None
    term = rbac.scope_for_scheduled_work(
        MembershipTerm.objects.select_related("plan", "membership__makerspace"),
        makerspace_id=space.pk, field="membership__makerspace_id",
    ).filter(pk=pk, membership__renewal_cancelled_at__isnull=True, next_term__isnull=True).exclude(
        status="cancelled").first()
    if term is None:
        return None
    at = dict(_steps(space, term)).get(reminder.kind)
    if at is None or not _speaks_about(space, term, reminder.subject, reminder.due_at, reminder.kind, at):
        return None
    if at > now:  # more grace since it was planned
        return at
    if not feature_enabled(space, "membership.lifecycle_mail") or not _terms(space).filter(pk=pk).exists():
        return now + RETRY
    return None


def build(space, reminder, now, local_tz):
    if _current(space, reminder, now) is None:
        retry_at = _wait_until(space, reminder, now)
        if retry_at:
            release_claim(makerspace=space, reminder=reminder, retry_at=retry_at)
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
    discover=discover, build=build, dispatch=dispatch, waits_for_quiet_hours=True,
)
