"""Whether a person has anything to do with a space.

Member routes address a space by number. To somebody with nothing there, such a space answers exactly like one that
does not exist: ask here first, before the space is looked up, its switches, the body and anything else that could
tell the two apart. When in doubt a relation counts: this only decides who may learn that the space exists, and
every route still checks what the person may do there.
"""
from django.db.models import Q
from rest_framework.exceptions import NotFound

from apps.makerspaces.models import (
    GuardianConsent, GuestPass, GuestPassInvite, Makerspace, MakerspaceMembership, MembershipRequest, MinorProfile,
    VolunteerCredit, VolunteerHourEntry,
)


def _own_rows(user, makerspace_id):
    """What ties a person to a space, ended or not, the common ties first. Each is asked only if none before it was."""
    from apps.bookings.models import Booking
    from apps.hardware_requests.models import HardwareRequest, PublicToolLoan
    from apps.machines.models import MachineServiceRequest
    from apps.presence.models import PresenceSession

    here = {"makerspace_id": makerspace_id}
    yield MakerspaceMembership.both_tracks().filter(user=user, **here)
    yield GuestPass.objects.filter(Q(holder=user) | Q(sponsor=user), **here)
    yield MinorProfile.objects.filter(Q(user=user) | Q(guardian_user=user), **here)
    yield GuardianConsent.objects.filter(guardian_user=user, profile__makerspace_id=makerspace_id)
    yield MembershipRequest.objects.filter(user=user, **here)
    yield HardwareRequest.objects.filter(requester=user, **here)
    yield PublicToolLoan.objects.filter(requester=user, **here)
    yield Booking.objects.filter(member=user, space__makerspace_id=makerspace_id)
    yield MachineServiceRequest.objects.filter(Q(member=user) | Q(requester=user), **here)
    yield PresenceSession.objects.filter(member=user, **here)
    yield VolunteerHourEntry.objects.filter(member=user, **here)
    yield VolunteerCredit.objects.filter(member=user, **here)
    yield from _invitations(user, makerspace_id)


def _invitations(user, makerspace_id):
    """Invitations to their confirmed address, used up or not: they were told of this space."""
    from apps.accounts.address_ownership import confirmed_address
    from apps.makerspaces.guest_pass_invites import invite_key

    address = confirmed_address(user)
    if address:
        # The key needs the number only, so a missing space costs the same questions as a foreign one.
        key = invite_key(Makerspace(pk=makerspace_id), address)
        yield GuestPassInvite.objects.filter(makerspace_id=makerspace_id, invite_key=key)
        yield MembershipRequest.objects.filter(
            makerspace_id=makerspace_id, user=None, kind=MembershipRequest.Kind.INVITE, invite_email=address)


def _has_event_place(user, makerspace_id):
    """A place at an event of this space, or at a joint event booked through it: that row lives in the host space, so
    this one question about the person's own rows is asked open. It costs the same for every space."""
    from apps.events.models import EventRegistration
    from apps.tenant_rls.context import bind

    with bind(None):
        return EventRegistration.objects.filter(
            Q(event__makerspace_id=makerspace_id) | Q(registered_via_makerspace_id=makerspace_id), member=user).exists()


def has_to_do_with(user, makerspace_id):
    """An own row there, own money, or authority through an organization or a single resource.

    Staff and member rows are among the own rows. The authority is asked for directly: the general question skips
    lookups for an archived space, which would then answer faster than a missing one.
    """
    from apps.accounts.rbac_organizations import _org_actions_for
    from apps.makerspaces.resource_grant_sources import has_authority
    from apps.payments.member_access import member_may_see_own_charges

    return bool(any(rows.exists() for rows in _own_rows(user, makerspace_id))
                or member_may_see_own_charges(user, makerspace_id)
                or _has_event_place(user, makerspace_id)
                or _org_actions_for(user, makerspace_id)
                or has_authority(user, makerspace_ids=[makerspace_id]))


def hide_from_strangers(user, makerspace_id):
    """404 for a person with nothing there. Platform accounts get their own refusal from the account check."""
    if getattr(user, "account_kind", None) == "member" and not has_to_do_with(user, makerspace_id):
        raise NotFound()
