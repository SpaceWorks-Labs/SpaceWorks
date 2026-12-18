"""A session's effective state, read from the session row plus its append-only amendments.

A closed session is never edited, so what staff decided afterwards is derived here: the
latest duration correction, the member an unattributed device session was assigned to,
and whether staff confirmed it. Callers that list many sessions prefetch `amendments`.
"""

from rest_framework.exceptions import APIException

from apps.makerspaces.constants import MACHINE_SESSIONS_FEATURE

# The device adapter imports this name. Keep it tied to the registered feature.
FEATURE = MACHINE_SESSIONS_FEATURE

class MachineSessionsOpen(APIException):
    status_code = 409
    default_code = "machine_sessions_open"

    def __init__(self, message):
        super().__init__({"detail": message, "code": self.default_code})


def sessions_on(makerspace):
    from apps.makerspaces.platform import feature_enabled
    return feature_enabled(makerspace, MACHINE_SESSIONS_FEATURE)


def require_sessions(makerspace):
    from rest_framework.exceptions import NotFound
    if not sessions_on(makerspace):
        raise NotFound()
    return makerspace


def require_sessions_switch_off_allowed(space_id, new_features):
    from django.db import transaction
    from django.db.models import Q
    from django.utils.translation import gettext

    from apps.machines.models import Machine, MachineSession
    from apps.makerspaces.models import Makerspace

    if not space_id or MACHINE_SESSIONS_FEATURE in (new_features or ()):
        return
    stored = Makerspace.objects.filter(pk=space_id).values_list("enabled_features", flat=True).first()
    if MACHINE_SESSIONS_FEATURE not in (stored or ()):
        return
    with transaction.atomic():
        # Settings writers hold the makerspace lock. Also take the machine locks
        # so unlimited session starts can keep using only their own machine lock.
        list(Machine.objects.select_for_update(no_key=True).filter(makerspace_id=space_id)
             .order_by("pk").values_list("pk", flat=True))
        sessions = MachineSession.objects.filter(makerspace_id=space_id)
        held = (Q(flagged=True) | Q(member__isnull=True)) & ~Q(amendments__kind="confirm")
        if sessions.filter(Q(ended_at__isnull=True) | held).exists():
            raise MachineSessionsOpen(gettext("Stop or confirm all machine sessions before turning sessions off."))


def _amendments(session):
    return list(session.amendments.all())


def _latest(session, kind):
    rows = [row for row in _amendments(session) if row.kind == kind]
    return rows[-1] if rows else None


def effective_minutes(session):
    correction = _latest(session, "correct")
    return correction.minutes if correction is not None else session.duration_minutes


def effective_member_id(session):
    assignment = _latest(session, "assign")
    return assignment.member_id if assignment is not None else session.member_id


def effective_member(session):
    assignment = _latest(session, "assign")
    return assignment.member if assignment is not None else session.member


def confirmed(session):
    return _latest(session, "confirm") is not None


def needs_review(session):
    """Closed, auto-stopped or unattributed, and not yet confirmed by staff."""
    if session.ended_at is None:
        return False
    return (session.flagged or session.member_id is None) and not confirmed(session)


def status(session):
    if session.ended_at is None:
        return "live"
    return "review" if needs_review(session) else "closed"


def charge_state(session, payment=None):
    """The session's billing state, including an unresolved charge failure."""
    if session.service_request_id:
        return "job"
    if not session.billable:
        return "none"
    if payment is not None:
        return "raised"
    if session.ended_at is None:
        return "running"
    if needs_review(session):
        return "held"
    from apps.machines.sessions_billing import CHARGE_FAILED, charge_audits
    last_action = charge_audits(makerspace_id=session.makerspace_id, session_id=str(session.pk)).order_by(
        "-pk",
    ).values_list("action", flat=True).first()
    if last_action == CHARGE_FAILED:
        return "failed"
    return "free"
