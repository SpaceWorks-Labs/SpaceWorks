"""Mail and reminders for scheduled archive and purge (#185 item 4).

Reminders go to the space's Space Managers before the archive (7 and 1 days) and before
the purge (30, 7 and 1 days). When several thresholds are already past (a short grace
period), ONE mail is sent and every passed threshold is marked, so nobody gets three
mails at once. Keys live in ``SpaceControlState.reminders_sent`` and reset with the schedule.
"""

from django.utils.translation import gettext, ngettext
import math

from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

from apps.makerspaces.local_time import to_local

from .notifications import schedule_manager_mail

ARCHIVE_REMINDER_DAYS = (7, 1)
PURGE_REMINDER_DAYS = (30, 7, 1)


def _day(space, moment):
    """The moment in the space's own timezone (decision 627 rule 2), never the platform zone."""
    return f"{to_local(space, moment):%Y-%m-%d %H:%M %Z}"


def schedule_set_mail(space, state):
    name = space.name
    if state.archive_on:
        when, days = _day(space, state.archive_on), state.purge_grace_days

        def body():
            return gettext(
                "The platform operator has scheduled %(name)s to be archived on %(when)s.\n\n"
                "After archiving, its data is kept for %(days)s days and then permanently deleted. "
                "Export anything you need before then. Contact the platform operator if this is a mistake."
            ) % {"name": name, "when": when, "days": days}
    else:
        when = _day(space, state.purge_due_at)

        def body():
            return gettext(
                "%(name)s is archived and is scheduled to be permanently deleted on %(when)s.\n\n"
                "Contact the platform operator if you need anything from it before then."
            ) % {"name": name, "when": when}
    schedule_manager_mail(space.pk, subject=lambda: gettext("%(name)s: archive and deletion scheduled") % {"name": name},
                          body=body, event="space_control_schedule_set")


def schedule_cancelled_mail(space):
    name = space.name
    schedule_manager_mail(space.pk, subject=lambda: gettext("%(name)s: scheduled archive cancelled") % {"name": name},
                          body=lambda: gettext(
                              "The platform operator cancelled the scheduled archive or deletion of %(name)s."
                          ) % {"name": name},
                          event="space_control_schedule_cancelled")


def archived_mail(space, state):
    name, when = space.name, _day(space, state.purge_due_at)
    schedule_manager_mail(space.pk, subject=lambda: gettext("%(name)s has been archived") % {"name": name},
                          body=lambda: gettext(
                              "%(name)s was archived as scheduled. Its data will be permanently deleted on "
                              "%(when)s unless the platform operator cancels it."
                          ) % {"name": name, "when": when},
                          event="space_control_scheduled_archive")


def reminder_filter(now):
    """Select schedules with an unsent threshold inside the reminder window."""
    due = Q(pk__in=[])
    for kind, field, offsets in (("archive", "archive_on", ARCHIVE_REMINDER_DAYS),
                                 ("purge", "purge_due_at", PURGE_REMINDER_DAYS)):
        for days in offsets:
            threshold = Q(**{f"{field}__gt": now, f"{field}__lte": now + timedelta(days=days)})
            threshold &= ~Q(reminders_sent__contains=[f"{kind}:{days}"])
            if kind == "purge":
                threshold &= Q(archive_on__isnull=True)
            due |= threshold
    return due


def due_reminder(state, now=None):
    """(kind, days_left, keys_to_mark) for the reminder this state owes now, else None."""
    now = now or timezone.now()
    if state.archive_on is not None:
        kind, moment, offsets = "archive", state.archive_on, ARCHIVE_REMINDER_DAYS
    elif state.purge_due_at is not None:
        kind, moment, offsets = "purge", state.purge_due_at, PURGE_REMINDER_DAYS
    else:
        return None
    if moment <= now:
        return None
    days_left = math.ceil((moment - now).total_seconds() / 86400)
    keys = [f"{kind}:{days}" for days in offsets
            if days_left <= days and f"{kind}:{days}" not in (state.reminders_sent or [])]
    return (kind, days_left, keys) if keys else None


def send_reminder(state, now=None):
    """Mail the owed reminder and record it; returns whether one was sent.

    fix839: the control-state row is locked and re-read, and `reminders_sent` is recorded in the same
    transaction as the (on_commit) mail, so two overlapping beat sweeps cannot both send the same reminder or
    overwrite each other's `reminders_sent`.

    A schedule from before the space moved will never run (backend-B07-r8 P4). It is cleared here instead of
    announcing a deletion that does not happen."""
    from django.db import transaction

    from .services_schedule import _dropped_for_move, _locked_pair
    from .write_policy import control_context

    with transaction.atomic():
        with control_context():
            space, locked = _locked_pair(state.pk)
            if locked is None or (locked.has_schedule and _dropped_for_move(space, locked)):
                return False
        return _send_reminder_locked(locked, now)


def _send_reminder_locked(state, now=None):
    owed = due_reminder(state, now)
    if owed is None:
        return False
    kind, days_left, keys = owed
    space = state.makerspace
    name, archive = space.name, kind == "archive"
    moment = state.archive_on if archive else state.purge_due_at
    when_day = _day(space, moment)

    def subject():
        text = (ngettext("Reminder: %(name)s will be archived in %(days)s day",
                         "Reminder: %(name)s will be archived in %(days)s days", days_left) if archive else
                ngettext("Reminder: %(name)s will be permanently deleted in %(days)s day",
                         "Reminder: %(name)s will be permanently deleted in %(days)s days", days_left))
        return text % {"name": name, "days": days_left}

    def body():
        text = (gettext("%(name)s will be archived on %(when)s.") if archive
                else gettext("%(name)s will be permanently deleted on %(when)s."))
        return (text % {"name": name, "when": when_day} + "\n\n"
                + gettext("Export anything you need before then. Contact the platform operator to cancel."))

    schedule_manager_mail(space.pk, subject=subject, body=body, event=f"space_control_{kind}_reminder")
    state.reminders_sent = [*(state.reminders_sent or []), *keys]
    state.save(update_fields=["reminders_sent", "updated_at"])
    return True
