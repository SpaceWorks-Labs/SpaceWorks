"""Shared steps of the guest-pass invitation tests."""
from apps.makerspaces.guest_pass_sponsoring import settle_invite
from apps.makerspaces.models import GuestPassInvite, MakerspaceMembership


def settle_invites():
    """What the worker does after a member's request."""
    for pk in list(GuestPassInvite.objects.filter(settled_at__isnull=True).order_by("pk").values_list("pk", flat=True)):
        settle_invite(pk)


def known_here(space, person):
    """Tie a person to the space without making them a member now: staff give a pass at once only to such people."""
    from tests.makerspaces.test_membership_j1 import member_role
    MakerspaceMembership.objects.create(makerspace=space, user=person, assigned_role=member_role(space), role="custom",
                                        status="revoked")
    return person
