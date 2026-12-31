"""When a supervised session must end without its instructor ending it (decision 2193).

* Losing the right to instruct (access revoked or expired, membership ended, account
  restricted) refuses new supervisees and new uses at once, and closes the session as soon
  as no use is running -- a run already under way is never cut for this.
* A session nobody closed ends at the space's closing time, like a forgotten member session.
"""

from django.db import transaction
from django.db.models import F
from django.utils import timezone
from django.utils.translation import gettext
from rest_framework.exceptions import APIException

from apps.audit.services import record

from . import supervised
from .models import SupervisedSession, SupervisedUse
from .sessions_rules import SessionRefused


def may_still_lead(session):
    person = session.instructor
    if person is None or not person.is_active or person.access_status != "active":
        return False
    try:
        return supervised.may_instruct(person, session.machine)
    except APIException:
        return False


def require_still_instructs(session):
    if not may_still_lead(session):
        raise SessionRefused("instructor_right_lost", gettext(
            "The instructor of this session no longer has the right to instruct on this machine. "
            "End the running uses and close the session."))


def _close(session, at, *, actor, cause):
    from .tagout_sessions import billable_end
    at = billable_end(session.machine_id, session.opened_at, max(at, session.opened_at))
    running = SupervisedUse.objects.filter(session=session, ended_at__isnull=True)
    running.filter(started_at__lt=at).update(ended_at=at)
    running.update(ended_at=F("started_at"))
    session.closed_at, session.closed_by = at, actor
    session.save(update_fields=["closed_at", "closed_by"])
    record(actor, "machine_session.supervised_closed", makerspace=session.makerspace, target=session, meta={
        "supervised_session_id": session.pk, "machine_id": session.machine_id,
        "machine_type_id": session.machine.machine_type_id, "uses": session.uses.count(), "cause": cause})
    return session


@transaction.atomic
def close_if_instructor_lost(session, *, actor=None):
    """Close `session` when its instructor lost the right and nobody is using the machine."""
    session = supervised._locked(session)
    if (session.closed_at is not None or may_still_lead(session)
            or SupervisedUse.objects.filter(session=session, ended_at__isnull=True).exists()):
        return None
    return _close(session, timezone.now(), actor=actor, cause="instructor_right_lost")


@transaction.atomic
def settle(session, *, now):
    """The sweep's step for one open session: closing time first, then a lost instructor."""
    from apps.makerspaces.opening_hours import closing_time

    session = supervised._locked(session)
    if session.closed_at is not None or not supervised.supervised_on(session.makerspace):
        return False
    closes = closing_time(session.makerspace, session.opened_at)
    if closes is not None and closes <= now:
        _close(session, closes, actor=None, cause="closing")
        return True
    return close_if_instructor_lost(session) is not None


@transaction.atomic
def close_for_outage(machine, *, actor, cause):
    """An unsafe machine ends its supervised session and every running use at once."""
    for row in SupervisedSession.objects.filter(
            makerspace_id=machine.makerspace_id, machine_id=machine.pk, closed_at__isnull=True).order_by("pk"):
        session = supervised._locked(row)
        if session.closed_at is None:
            _close(session, timezone.now(), actor=actor, cause=cause)


def open_rows(limit):
    from apps.accounts import rbac
    from apps.makerspaces.scheduled_scope import live_space_ids
    from apps.operations.cloud_jobs import rotation

    rows = SupervisedSession.objects.filter(
        closed_at__isnull=True, makerspace_id__in=live_space_ids(supervised.FEATURE)).select_related("makerspace")
    # Open sessions that are not due yet stay in this list, so each run takes the next ones in turn.
    return rotation.turn(rbac.scope_for_scheduled_work(rows), "machine-supervised-sessions", limit)
