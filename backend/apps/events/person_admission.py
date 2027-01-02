"""Which accounts an event's staff may name by account id (aud-security F1, P2-F1).

An account id is a guessable integer, so naming one must never answer anything about a stranger. Staff may
register or crew-add only a current member or staff of the host space, or a person already taking part in the
event; a member of an accepted co-host may also be PROPOSED for a contributor role, which that person accepts.
Every other id, real or not, answers the same 404. A stranger joins by signing up or accepting an invitation.
"""
from django.db.models import Exists, OuterRef, Q
from django.http import Http404
from django.utils.translation import gettext

from apps.accounts.models import User
from apps.makerspaces.models import MakerspaceMembership
from apps.organizations.audience import active_accounts, eligible_accounts
from apps.tenant_rls.context import reach_context


def _members_of(space_ids):
    # Both tracks: a staff-only account is as much a person of the space as a member.
    return Exists(MakerspaceMembership.all_tracks.filter(
        user_id=OuterRef("pk"), makerspace_id__in=space_ids, status="active"))


def _granted(event):
    from .models_staff_grants import EventStaffGrant

    granted = Q(event_id=event.pk)
    if event.series_id:
        granted |= Q(series_id=event.series_id)
    return Exists(EventStaffGrant.objects.filter(granted, user_id=OuterRef("pk"), revoked_at__isnull=True,
                                                 makerspace_id=event.makerspace_id))


def _known(event):
    """People this event's staff can already see: the host space's own, and those who joined the event themselves."""
    from .contributions.models_crew import EventCrewMember
    from .contributions.models_roles import EventRoleAssignment
    from .models import EventRegistration

    return (Q(_members_of([event.makerspace_id]))
            | Q(Exists(EventRegistration.objects.filter(member_id=OuterRef("pk"), event_id=event.pk)))
            | Q(Exists(EventCrewMember.objects.filter(member_id=OuterRef("pk"), event_id=event.pk)))
            # A staff-made proposal proves nothing about the person's consent, so it does not count.
            | Q(Exists(EventRoleAssignment.objects.filter(member_id=OuterRef("pk"), event_id=event.pk, origin="self")))
            | Q(_granted(event)))


def _get(event, member_id, others=None):
    allowed = _known(event) if others is None else _known(event) | others
    account = active_accounts().filter(allowed, pk=member_id).first()
    if account is None:
        raise Http404(gettext("Not found."))
    return account


def shares_contact(event, account):
    """Whether the account's own email and phone may be copied for the host space's staff.

    Narrower than ``_known``: only the host space's own people and those who did something themselves (signed up for
    the crew, asked for a role, took a staff link). A registration or crew place that staff made proves nothing, not
    even a cancelled one, or registering a person twice would hand over their address (aud-security R6). A
    registration does not say who made it, so it never counts here; its own contact details are simply kept.
    """
    from .contributions.models_crew import EventCrewMember
    from .contributions.models_roles import EventRoleAssignment

    own = (Q(_members_of([event.makerspace_id]))
           | Q(Exists(EventCrewMember.objects.filter(member_id=OuterRef("pk"), event_id=event.pk, origin="signup")))
           | Q(Exists(EventRoleAssignment.objects.filter(member_id=OuterRef("pk"), event_id=event.pk, origin="self")))
           | Q(_granted(event)))
    return active_accounts().filter(own, pk=account.pk).exists()


def registrable_account(event, member_id):
    """The account staff may register, for an audience that also admits people without a host membership."""
    from .organization_audience import AUDIENCE, eligible_event_accounts

    person = User.objects.filter(pk=member_id)
    invited = Q(pk__in=eligible_event_accounts(event, person).values("pk")) if event.registration_audience == AUDIENCE else None
    return _get(event, member_id, invited)


def crew_account(event, member_id):
    """The account staff may add to the crew: it gets a place at once, so co-host members sign up themselves."""
    return _get(event, member_id)


def proposable_account(event, member_id):
    """The account staff may propose for a contributor role.

    A co-host's memberships belong to the co-host, so the lookup also reaches the spaces that accepted.
    """
    from .models_collaborators import EventCollaborator

    spaces = list(EventCollaborator.objects.filter(
        event_id=event.pk, status=EventCollaborator.Status.ACCEPTED).values_list("makerspace_id", flat=True))
    organizers = event.organizers.values("organization_id")
    person = User.objects.filter(pk=member_id)
    with reach_context(spaces, label="events.proposable_account"):
        return _get(event, member_id, Q(_members_of(spaces))
                    | Q(pk__in=eligible_accounts(organizers, person).values("pk")))
