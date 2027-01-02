"""Who may start a machine session, and why not (#158.3).

Every refusal is a typed code, checked in this order: the person (account standing,
membership and waiver, check-in, machine access grant), then the machine (down or under
maintenance, maintenance lockout, someone else's booking, already in use). Staff
starting a session for a member go through exactly the same checks: staff may correct a
session's time afterwards, never override machine access or check-in.
"""

from django.utils.translation import gettext
from django.utils import timezone
from rest_framework.exceptions import APIException
from apps.machines.constants import MACHINE_DOWNTIME_STATES


class SessionRefused(APIException):
    status_code = 409
    default_code = "session_refused"

    def __init__(self, code, detail, *, status_code=409, **extra):
        super().__init__({"detail": detail, "code": code, **extra}, code)
        self.status_code = status_code
        self.code = code


def _person(machine, member):
    from apps.hardware_requests.lending_privacy import about_person  # what only member managers read (2408)
    from apps.presence.guard import (
        MemberPresenceRequired, MembershipPaused, PresenceRequired, WaiverAcceptanceRequired)
    from apps.presence.guest_guard import require_member_or_guest
    if member is None or getattr(member, "access_status", "active") != "active" or not member.is_active:
        raise about_person(SessionRefused("member_restricted", gettext(
            "This account is restricted or suspended, so it cannot start a machine session."), status_code=403),
            "member_restricted")
    from apps.makerspaces.minors_guard import require_minor_clearance  # decision 223 (k)
    require_minor_clearance(member, machine.makerspace, "machine")
    try:
        return require_member_or_guest(member, machine.makerspace)
    except WaiverAcceptanceRequired:
        raise SessionRefused("waiver_acceptance_required", gettext("Accept the space's current waiver first."),
                             status_code=403)
    except PresenceRequired:
        raise SessionRefused("presence_required", gettext("Check in at the space before starting a machine."))
    except MembershipPaused:
        raise about_person(SessionRefused("membership_paused", gettext(
            "This membership is paused in this space. Ask the people who manage members here to resume it."),
            status_code=403), "membership_paused")
    except MemberPresenceRequired:
        raise about_person(SessionRefused("membership_required", gettext(
            "Only active members of this space can use its machines."), status_code=403), "membership_required")


def _machine(machine, member, now):
    from apps.machines import booking_gate
    from apps.machines.lockout import require_not_locked_out
    from apps.machines.models import MachineServiceRequest, MachineSession
    if not machine.is_active or machine.status in MACHINE_DOWNTIME_STATES:
        raise SessionRefused("machine_unavailable", gettext("This machine is down or under maintenance."))
    require_not_locked_out(machine)
    from apps.machines.supervised import open_session_for
    if open_session_for(machine) is not None:
        raise SessionRefused("machine_in_use", gettext("A supervised workshop session is using this machine."))
    booking_gate.check(machine, member, purpose="session", at=now)
    live = MachineSession.objects.filter(machine_id=machine.pk, ended_at__isnull=True).first()
    if live is not None and live.member_id == getattr(member, "pk", None):
        raise SessionRefused("session_already_live", gettext("You already have a live session on this machine."),
                             session_id=live.pk)
    running_job = MachineServiceRequest.objects.filter(
        assigned_machine_id=machine.pk, status=MachineServiceRequest.Status.IN_PROGRESS).exists()
    if live is not None or running_job:
        raise SessionRefused("machine_in_use", gettext("Someone is using this machine right now."))


def require_can_start(machine, member, *, actor=None, now=None):
    """`actor` is who starts it: for somebody else they read a personal refusal only if they manage members."""
    from apps.hardware_requests.lending_privacy import refusals_about
    now = now or timezone.now()
    with refusals_about(actor, machine.makerspace_id, member):
        admission = _person(machine, member)
    if admission.guest_pass is None:
        from apps.machines.access_grants import REASON_TEXT, can_use
        allowed, reason = can_use(member, machine, now=now)
        if not allowed:
            raise SessionRefused(reason, gettext(REASON_TEXT[reason]), status_code=403)
    else:
        from apps.machines.guest_access import require_guest_machine
        require_guest_machine(admission.guest_pass, member, machine.makerspace, machine=machine)
    _machine(machine, member, now)


def refusal(machine, member, *, now=None):
    """The refusal `require_can_start` would raise, as `{code, detail, ...}`, or None."""
    try:
        require_can_start(machine, member, now=now)
    except APIException as exc:
        detail = exc.detail if isinstance(exc.detail, dict) else {"detail": str(exc.detail)}
        return {key: value for key, value in detail.items()} | {"code": str(detail.get("code") or exc.default_code)}
    return None
