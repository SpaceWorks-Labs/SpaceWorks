from dataclasses import dataclass, replace

from django.utils import timezone

from apps.accounts.staff_identity import is_person
from apps.accounts.claim_sessions import claim_context
from apps.accounts.models import User
from apps.makerspaces.models import MakerspaceMembership, MakerspaceWaiver
from apps.makerspaces.servability import is_servable
from apps.makerspaces.waiver_state import current_acceptance
from apps.presence.models import PresenceSession
from apps.separability.registry import runtime_active


class MemberPresenceRequired(Exception):
    code = "membership_required"
    default_detail = "An active membership is required."


class MembershipPaused(MemberPresenceRequired):
    """Decision 2124: the membership is paused here. A subclass, so every place that refuses a non-member refuses this."""
    code = "membership_paused"
    default_detail = "This membership is paused in this space. Ask the people who manage members here to resume it."


class WaiverAcceptanceRequired(Exception):
    """No acceptance of the space's current waiver: never accepted, an older version, or a moved membership whose
    acceptance was cleared on import (decision 2368). The text says where to accept it."""
    code = "waiver_acceptance_required"
    default_detail = "Accept this space's current waiver first. Members accept it in their member area; guests at the desk."


class PresenceRequired(Exception):
    code = "presence_required"
    default_detail = "An active presence session is required."


@dataclass(frozen=True)
class ActiveMemberPresence:
    # Membership is absent only for the request-proposal path when the makerspace has
    # deliberately disabled its community membership module.
    membership: MakerspaceMembership | None
    accepted_waiver: MakerspaceWaiver | None
    # Also None for the identity-only request path; no current caller reads it there.
    session: PresenceSession | None
    # Decision 223: the live guest pass that admitted a non-member, else None.
    guest_pass: object | None = None


def require_active_account(user, makerspace):
    """Require a servable makerspace and an unrestricted authenticated account.

    This is deliberately narrower than `require_active_member`: public borrow requests
    are proposals that staff must accept, so a makerspace without the community
    membership module can admit them without inventing a tenant-binding membership row.
    Hardware and facility actions must keep using the member guards below.
    """
    _require_active_identity(user, makerspace)
    return ActiveMemberPresence(None, None, None)


def require_active_member(user, makerspace, *, return_only=False, paused_ok=False):
    """Identity, membership and waiver -- the half that is not about being here.

    Split out of `require_active_member_presence` for the flows where physical presence
    is not the relevant factor. **Event registration is the caller:** signing up is
    planning to attend rather than attending, so a member registering in advance from
    home cannot hold an open session, and a member of a collaborating space can never
    hold one at the host at all. Presence for an event is established later, by the
    staff-scanned QR check-in, which is stronger evidence than a self-declared session
    because a staffer observed the person.

    Returns the same shape with `session=None`, because this half never looked for one.
    Advance bookings also use this identity/membership/waiver guard; presence is
    established separately when the member arrives.
    Keeping it as the single implementation of the membership and waiver rules is the
    point: two copies would drift, and the copy that drifted would be an auth rule.

    A paused membership is refused like one that is not active (decision 2124), except for giving
    something back and for `paused_ok` callers: reading what the member already has, answering about
    a past visit, and reporting a broken machine.
    """
    _require_active_identity(user, makerspace, return_only=return_only)
    membership = MakerspaceMembership.objects.filter(
        user=user, makerspace=makerspace, status="active"
    ).select_related("accepted_waiver", "makerspace").first()
    if membership is None:
        raise MemberPresenceRequired()
    context = claim_context(user)
    if context is not None and membership.pk != context.membership_id:
        raise MemberPresenceRequired()
    if not (return_only or paused_ok):
        from apps.makerspaces.membership_freeze import is_frozen
        if is_frozen(membership):
            raise MembershipPaused()
    waiver = MakerspaceWaiver.objects.filter(
        makerspace=makerspace, is_active=True
    ).first()
    if waiver and not current_acceptance(membership, active_waiver=waiver):
        raise WaiverAcceptanceRequired()
    return ActiveMemberPresence(membership, waiver, None)


def require_active_principal(user, makerspace):
    """`require_active_account` for any account kind (events programme surfaces).

    Staged forms, reimbursements and payouts serve staff and finance reviewers as well
    as members, so they cannot use the member-only identity check; the account
    lifecycle refusals are the same.
    """
    _require_active_identity(user, makerspace, any_kind=True)
    return ActiveMemberPresence(None, None, None)


def _require_active_identity(user, makerspace, *, any_kind=False, return_only=False):
    if not is_servable(makerspace) or not (
        user
        and user.is_authenticated
        and user.pk
        and (any_kind or is_person(user))
        and user.is_active
        and (user.access_status == User.AccessStatus.ACTIVE
             or (return_only and user.access_status == User.AccessStatus.RESTRICTED))
        and not user.is_tenant_dump_stub
        and not user.retired_at
        and not user.deletion_requested_at
        and not user.account_purged_at
    ):
        raise MemberPresenceRequired()


def require_active_member_presence(user, makerspace, *, return_only=False):
    """Membership, then waiver, then an open check-in session.

    **The session requirement is skipped when `apps.presence` is tombstoned, and only
    that one.** This is the single place in the separability work where removing an app
    changes behaviour instead of only removing a surface, so it is worth being explicit
    about why.

    Member-facing hardware and facility surfaces call this as a bare precondition --
    self-checkout, staff direct handout, and the two public
    machine-service surfaces. Public request submission also calls it while the
    membership module is enabled; with that module off, the staff-reviewed proposal
    path uses `require_active_account` instead. A deployment that does not ship check-in
    has no session for any guarded surface to find, so leaving the requirement hard
    would not make those flows stricter, it would make every one of them refuse forever.
    That is a broken install, which is exactly the outcome `separability.E007` exists to
    reject; a tombstone is supposed to yield a smaller system, not a stuck one.

    Membership and the waiver are still enforced, so the identity and liability factors
    are untouched, and so are the Hard Rules' non-negotiables (a box QR scan and an
    issue photo), which live in the workflow rather than here. What lapses is only
    "is this member physically checked in right now", which a deployment without
    check-in cannot answer and has decided it does not need to.

    **Event registration used to be a seventh caller and deliberately is not any more**
    -- see `require_active_member`. These are all hardware and facility actions, where
    "is this member here right now" is the whole question; registering for a future event
    is not.
    """
    active = (require_active_member(user, makerspace, return_only=True) if return_only
              else require_active_member(user, makerspace))
    from apps.makerspaces.platform import module_enabled
    if not runtime_active("presence") or not module_enabled(makerspace, "presence"):
        return active
    session = PresenceSession.objects.filter(
        member=user, makerspace=makerspace, ended_at__isnull=True,
        expires_at__gt=timezone.now(),
    )
    context = claim_context(user)
    if context is not None:
        session = session.filter(
            created_via_claim_session__session_id=context.session_id,
            expires_at__lte=context.absolute_expires_at,
        )
    session = session.order_by("-started_at", "-id").first()
    if session is None:
        raise PresenceRequired()
    return replace(active, session=session)
