"""What a sponsoring member may learn about the addresses they invite: nothing (decision 2278).

Every invitation is remembered in the audit log, whether or not the address has an account. The guest limit
and the reuse of an operation id are decided from that record, so a known, an unknown and an ineligible
address get the same answers. A guest becomes visible to the sponsor only by taking part themselves.
The record holds a keyed fingerprint, never the address.
"""
from django.db.models import Exists, OuterRef, Q
from django.utils.translation import gettext

from apps.accounts.audit_events import fingerprint
from apps.audit import services as audit
from apps.audit.models import AuditLog
from apps.makerspaces.guest_pass_policy import GuestPassError
from apps.makerspaces.local_time import local_day_bounds, to_local
from apps.makerspaces.models import GuestPass

ACTION = "membership.guest_invited"
#: Refusals that concern the guest: the sponsor gets the generic answer instead.
GUEST_SIDE = frozenset({"guest_not_eligible", "already_member", "pass_exists_today", "visit_cap_reached"})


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


def places_used(sponsor, makerspace, now):
    """Addresses invited today, plus live passes staff issued in the sponsor's name.

    A pass the sponsor could see and that ended early gives its place back; anything else that ended stays
    counted, because a place that comes back would show that the address has an account.
    """
    start, _ = local_day_bounds(makerspace, to_local(makerspace, now).date())
    invited = set(AuditLog.objects.filter(makerspace=makerspace, actor=sponsor, action=ACTION, created_at__gte=start)
                  .values_list("meta__invite_key", flat=True))
    live = GuestPass.objects.filter(makerspace=makerspace, sponsor=sponsor, status__in=GuestPass.LIVE_STATUSES,
                                    valid_until__gt=now)
    own = live.filter(issued_by=sponsor)
    ended = visible_to_sponsor(sponsor, makerspace).filter(
        issued_by=sponsor, valid_until__gt=now, status__in=(GuestPass.Status.REVOKED, GuestPass.Status.CONVERTED),
    ).exclude(holder_id__in=own.values("holder_id"))
    given_back = {invite_key(makerspace, email) for email in ended.values_list("holder__email", flat=True)}
    return len(invited - given_back) + live.exclude(issued_by=sponsor).count()
