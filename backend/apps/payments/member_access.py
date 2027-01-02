"""Payments-only member access for charges that outlive makerspace archival.

Archived spaces remain closed to ordinary member activity, but hiding receipts or
blocking an existing debt would strand money that may already have moved. This narrow
exception therefore lives in payments and must not become a general archived-space gate.
"""

from apps.makerspaces.member_activity_service import active_member_memberships
from apps.makerspaces.models import MakerspaceMembership


def member_payment_memberships(user):
    """Memberships whose payment surfaces may be used, former ones and archived spaces included.

    A person who left, or was removed, still sees and pays their own old charges there
    (decision 2382). Being listed here is no authority to act as a member: only
    `member_payment_actor` says that, and the rows come from `member_payment_queryset`.
    """
    if not _live(user):
        return MakerspaceMembership.objects.none()
    return MakerspaceMembership.objects.filter(user=user)


def _live(user):
    return bool(user and user.is_authenticated and user.pk and user.is_active)


def member_payment_actor(user, makerspace_id):
    """The ACTIVE membership that may see and settle THIS member's charges, archived or not.

    Delegates the identity predicate rather than restating it. Restating it once produced two
    copies of the same five-part security check in two apps, which is precisely the drift
    nobody notices until an audit compares them.
    """
    return active_member_memberships(user, allow_restricted=True).filter(makerspace_id=makerspace_id).first()


def former_member(user, makerspace_id):
    """Whether the caller's membership here is over: they see and pay old charges, and no more."""
    return member_payment_memberships(user).filter(
        makerspace_id=makerspace_id).exclude(status="active").exists()


def member_may_see_own_charges(user, makerspace_id):
    """Whether this caller may see the charges they themselves owe here.

    An active membership is the ordinary answer, but it cannot be the only one. A loan
    deposit or late fee is raised against a BORROWER, and borrowing needs an active
    account -- not a membership -- so an account-only borrower was told "an active
    membership is required" about a debt in their own name, with no way to read the
    amount or see that staff had settled it.

    The same holds for a FORMER member, also one who was removed: the debt outlives the
    membership (decision 2382). They get their own charges and nothing else: every member
    page, activity, booking and purchase asks for an active membership itself, and paying
    never brings the membership back.

    Deliberately narrow in two ways, because widening a money surface is exactly where
    a security check gets quietly lost:

    * the account itself must still be live (`is_active`). A restricted or suspended
      account is admitted on purpose (decision 260, G-1): paying a debt is how a
      restriction is cleared, so locking them out of their own charges made it permanent;
    * ownership is read through `member_payment_queryset`, already filtered to
      `member=user`, so it can only ever admit someone to their own money.

    A former member's pending charge for an application, membership or term counts only
    while paying it can still buy something (`admission_access`).
    """
    if member_payment_actor(user, makerspace_id) is not None:
        return True
    if not _live(user):
        return False
    from apps.payments.member_scope import member_payment_queryset

    return member_payment_queryset(user, makerspace_id).exists()
