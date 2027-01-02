"""What a sponsoring member may learn about the addresses they invite: nothing (decisions 2278, 2290).

Every invitation is remembered, whether or not the address has an account. The guest limit and the reuse of an
operation id are decided from that record, so a known, an unknown and an ineligible address get the same
answers. A guest becomes visible to the sponsor only by taking part themselves. The audit log holds a keyed
fingerprint; the typed address lives on the day's `GuestPassInvite` row alone.
"""
from django.db.models import CharField, Exists, OuterRef, Q
from django.db.models.functions import Cast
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


def _took_part():
    """The guest accepted the waiver, joined, or was checked in here while the pass ran."""
    from apps.presence.models import PresenceSession
    visits = PresenceSession.objects.filter(
        makerspace_id=OuterRef("makerspace_id"), member_id=OuterRef("holder_id"),
        started_at__gte=OuterRef("valid_from"), started_at__lt=OuterRef("valid_until"))
    return (Q(waiver_accepted_at__isnull=False) | Q(status__in=(GuestPass.Status.ACTIVE, GuestPass.Status.CONVERTED))
            | Exists(visits))


def visible_to_sponsor(sponsor, makerspace):
    return GuestPass.objects.filter(_took_part(), makerspace=makerspace, sponsor=sponsor)


def known_to_staff(passes):
    """Without the passes a member's invitation made whose guest has done nothing yet (decision 2335).

    Staff read those as the typed address (`guest_pass_staff_invites.listed`), the same with and without an account.
    Every staff list, search, count, report and export of passes goes through here.
    """
    return passes.filter(~Q(kind=GuestPass.Kind.SPONSORED) | ~Q(issuing_intent__operation="sponsored") | _took_part())


def not_a_guest_yet():
    """The invitations members sent whose guest staff do not know yet, with or without an account behind the address."""
    return Q(origin=GuestPassInvite.Origin.MEMBER) & (Q(guest_pass=None) | Q(guest_pass__in=unknown_to_staff()))


def counted_for_limit(within):
    """The rows a day's limit on guest passes counts (aud-security-3-r5 F3), as querysets that never overlap.

    An invitation takes its place when it is sent, taken back or not. Counting only the pass would make the number go
    up by one exactly for an address with an account.
    """
    return (known_to_staff(GuestPass.objects.filter(within)),
            GuestPassInvite.objects.filter(within).filter(not_a_guest_yet()))


def staff_may_use(guest_pass):
    """Whether staff may name this pass's holder by account number. Otherwise a number that works tells who was invited."""
    return guest_pass is not None and known_to_staff(GuestPass.objects.filter(pk=guest_pass.pk)).exists()


def unknown_to_staff():
    """Ids of the passes `known_to_staff` leaves out, over all spaces."""
    rows = GuestPass.objects.filter(kind=GuestPass.Kind.SPONSORED, issuing_intent__operation="sponsored")
    return rows.exclude(_took_part()).order_by().values("pk")


def without_unknown_guests(audit_rows):
    """Audit rows staff may read: the issue of such a pass would say that the address has an account."""
    ids = unknown_to_staff().annotate(as_text=Cast("pk", CharField())).values("as_text")
    return audit_rows.exclude(target_type="makerspaces.guestpass", target_id__in=ids)


def readable_by_staff(label, rows):
    """The same for one kind of row in a readable data export."""
    narrow = {"makerspaces.GuestPass": known_to_staff, "audit.AuditLog": without_unknown_guests}.get(label)
    return narrow(rows) if narrow else rows


def without_unknown_mail(email_logs):
    """Mail logs staff may read, without the notices sent to such a guest."""
    from apps.integrations.models_contract import NotificationEnvelope
    ids = unknown_to_staff().annotate(as_text=Cast("pk", CharField())).values("as_text")
    notices = NotificationEnvelope.objects.filter(source_kind="membership.guest_pass", source_id__in=ids)
    return email_logs.exclude(source_kind="notification.envelope", source_id__in=notices.order_by().values("pk"))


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
