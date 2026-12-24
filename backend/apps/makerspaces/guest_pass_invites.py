"""What a sponsoring member may learn about the addresses they invite: nothing (decisions 2278, 2290).

Every invitation is remembered, whether or not the address has an account. The guest limit and the reuse of an
operation id are decided from that record, so a known, an unknown and an ineligible address get the same
answers. A guest becomes visible to the sponsor only by taking part themselves. The audit log holds a keyed
fingerprint; the typed address lives on the day's `GuestPassInvite` row alone.
"""
from django.db.models import Exists, OuterRef, Q
from django.utils.translation import gettext

from apps.accounts.audit_events import fingerprint
from apps.audit import services as audit
from apps.audit.models import AuditLog
from apps.makerspaces.guest_pass_policy import GuestPassError
from apps.makerspaces.local_time import local_day_bounds, to_local
from apps.makerspaces.models import GuestPass, GuestPassInvite

ACTION = "membership.guest_invited"


def invite_key(makerspace, address):
    return fingerprint(f"guest-invite:{makerspace.pk}:{(address or '').strip().lower()}")


def is_replay(sponsor, makerspace, key, operation_id):
    """Whether this id already carried this address. The same id with another address is a 409."""
    if not operation_id:
        return False
    earlier = AuditLog.objects.filter(makerspace=makerspace, actor=sponsor, action=ACTION,
                                      meta__operation_id=operation_id).first()
    if earlier is None:
        return False
    if earlier.meta["invite_key"] != key:
        raise GuestPassError("operation_id_reused", gettext("That operation id belongs to a different record."),
                             status_code=409)
    return True


def remember(sponsor, makerspace, key, operation_id):
    audit.record(sponsor, "membership.guest_invited", makerspace=makerspace,
                 meta={"invite_key": key, "operation_id": operation_id or ""})


def visible_to_sponsor(sponsor, makerspace):
    """Passes whose guest accepted the waiver, joined, or was checked in here while the pass ran."""
    from apps.presence.models import PresenceSession
    visits = PresenceSession.objects.filter(
        makerspace_id=OuterRef("makerspace_id"), member_id=OuterRef("holder_id"),
        started_at__gte=OuterRef("valid_from"), started_at__lt=OuterRef("valid_until"))
    return GuestPass.objects.filter(
        Q(waiver_accepted_at__isnull=False) | Q(status__in=(GuestPass.Status.ACTIVE, GuestPass.Status.CONVERTED))
        | Exists(visits), makerspace=makerspace, sponsor=sponsor)


def _keys(rows, makerspace, now, statuses):
    rows = rows.filter(valid_until__gt=now, status__in=statuses)
    return {invite_key(makerspace, email) for email in rows.values_list("holder__email", flat=True)}


def todays(sponsor, makerspace, now):
    """The member's invitations of the current local day, taken back or not."""
    start, _ = local_day_bounds(makerspace, to_local(makerspace, now).date())
    return GuestPassInvite.objects.filter(makerspace=makerspace, invited_by=sponsor, created_at__gte=start,
                                          origin=GuestPassInvite.Origin.MEMBER)


def _given_back(sponsor, makerspace, now):
    """Guests the sponsor could see whose pass ended early. Any other ended pass stays counted, because a place
    that comes back would show that the address has an account."""
    ended = _keys(visible_to_sponsor(sponsor, makerspace).filter(issued_by=sponsor), makerspace, now,
                  (GuestPass.Status.REVOKED, GuestPass.Status.CONVERTED))
    return ended - _keys(GuestPass.objects.filter(makerspace=makerspace, sponsor=sponsor, issued_by=sponsor),
                         makerspace, now, GuestPass.LIVE_STATUSES)


def taking_part(sponsor, makerspace, now):
    """Fingerprints of the guests who use their pass now: the sponsor sees and withdraws those in the list."""
    return _keys(visible_to_sponsor(sponsor, makerspace), makerspace, now, GuestPass.LIVE_STATUSES)


def open_invites(sponsor, makerspace, now):
    """Addresses typed today that still use a place and are not in the sponsor's list of guests."""
    return todays(sponsor, makerspace, now).filter(withdrawn_at__isnull=True).exclude(
        invite_key__in=taking_part(sponsor, makerspace, now) | _given_back(sponsor, makerspace, now))


def places_used(sponsor, makerspace, now):
    """Addresses invited today and not taken back, plus live passes staff issued in the sponsor's name."""
    invited = set(todays(sponsor, makerspace, now).filter(withdrawn_at__isnull=True)
                  .values_list("invite_key", flat=True))
    staff_issued = GuestPass.objects.filter(
        makerspace=makerspace, sponsor=sponsor, status__in=GuestPass.LIVE_STATUSES, valid_until__gt=now,
    ).exclude(issued_by=sponsor).count()
    return len(invited - _given_back(sponsor, makerspace, now)) + staff_issued
