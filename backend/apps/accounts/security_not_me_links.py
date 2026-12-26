"""What a way in leaves behind outside the account: calendar links, browsers that get the person's alerts, staff
invitations they sent and an account merge in progress (``account_access_kinds`` lists every kind).

A calendar link is read without signing in, so signing out does not end it. It goes when it was made or renewed
since the earliest open alert; an older one stays, or every honest calendar would go silent. An open staff
invitation of that time goes too: an honest one can be sent again. A browser keeps no time of its last opt-in, so
all of them go with the sessions, as phones that get push messages do (``credential_revocation_helpers``).

A space that refuses the write does not keep anything alive: ``security_not_me_left``.
"""

import logging
from datetime import timedelta

from django.apps import apps
from django.db import DatabaseError, transaction
from django.db.models import Q
from django.utils import timezone

logger = logging.getLogger(__name__)
CALENDARS = (("events.MemberCalendarFeed", "membership__user"), ("events.PersonalCalendarFeed", "user"),
             ("bookings.BookingCalendarFeed", "user"), ("maintenance.MaintenanceCalendarFeed", "user"))
BROWSERS = (("notifications.BrowserAlertSubscription", {}),
            ("notifications.BrowserFirebaseRegistration", {"active": False}))


def _live(label, owner, user):
    """The person's live rows in every space, or ``None`` when this deployment has no such module."""
    try:
        model = apps.get_model(label)
    except LookupError:
        return None
    return model._base_manager.filter(**{owner: user, "revoked_at__isnull": True})


def _calendars(user, since):
    for label, owner in CALENDARS:
        rows = _live(label, owner, user)
        if rows is None:
            continue
        made = Q(created_at__gte=since)
        if label == "maintenance.MaintenanceCalendarFeed":  # keeps no time of a renewal, only its audit row
            from apps.audit.models import AuditLog

            made |= Q(pk__in=[int(pk) for pk in AuditLog.objects.filter(
                actor=user, action="maintenance.feed_rotated", created_at__gte=since,
            ).values_list("target_id", flat=True) if str(pk).isdigit()])
        else:
            made |= Q(rotated_at__gte=since)
        yield rows.filter(made), {}


def _browsers(user):
    for label, also in BROWSERS:
        rows = _live(label, "user", user)
        if rows is not None:
            yield rows.filter(**({"active": True} if also else {})), also


def _invitations(user, since):
    from apps.accounts.models import StaffInvitation

    return StaffInvitation.objects.filter(
        created_by=user, created_at__gte=since, accepted_at__isnull=True, revoked_at__isnull=True)


def count(user, since):
    """What ends, and how many older calendar links stay. Reads only."""
    from apps.accounts.security_not_me_left import given

    new = sum(rows.count() for rows, _also in _calendars(user, since))
    every = sum(rows.count() for rows in (_live(*item, user) for item in CALENDARS) if rows is not None)
    return {"calendar_links": new, "older_calendar_links": every - new,
            "browser_alerts": sum(rows.count() for rows, _also in _browsers(user)),
            "staff_invitations": _invitations(user, since).count(), "staff_roles": len(given(user, since))}


def end(user, since):
    """Switch them off for a locked ``user``. The caller audits the counts (``auth.not_me_used``)."""
    now = timezone.now()
    _cancel_merges(user, now)
    return {"calendar_links": sum(_revoke(*item, now) for item in _calendars(user, since)),
            "staff_invitations": _end_invitations(user, since, now)}


def end_browsers(user, now):
    """Every browser stops getting the person's notifications; they switch it on again where they want it."""
    return sum(_revoke(*item, now) for item in _browsers(user))


def browsers_stopped(alert):
    """Whether browsers were switched off by what ``alert`` tells about, which happened just before it was made."""
    for label, _also in BROWSERS:
        try:
            model = apps.get_model(label)
        except LookupError:
            continue
        if model._base_manager.filter(user_id=alert.user_id, revoked_at__gt=alert.sent_at - timedelta(minutes=1),
                                      revoked_at__lte=alert.sent_at).exists():
            return True
    return False


def lock_first(user):
    """What ending needs besides the account, locked before it: merges, spaces, invitations, as a merge and an
    acceptance do.

    Each invitation that ends writes an audit row in its space, and PostgreSQL checks that foreign key only at COMMIT.
    Without the space lock taken here, that check would wait for a deletion that holds the space and waits for the
    account. ``lock_only`` asks for no write admission: a space that is being moved must not stop the link.
    """
    from apps.accounts.account_merge_proofs import OPEN
    from apps.accounts.models import AccountMergeIntent as Intent, StaffInvitation
    from apps.core.lock_order import lock_makerspaces

    list(Intent.objects.select_for_update().filter(Q(survivor=user) | Q(source=user), state__in=OPEN).order_by("pk"))
    sent = StaffInvitation.objects.filter(created_by=user, accepted_at__isnull=True, revoked_at__isnull=True)
    lock_makerspaces(set(sent.values_list("makerspace_id", flat=True)), role="lock_only", pii_tenants=())
    list(sent.select_for_update().order_by("pk"))


def _end_invitations(user, since, now):
    from apps.audit import services as audit

    ended = 0
    for row in _invitations(user, since).select_related("makerspace").order_by("pk"):
        try:
            with transaction.atomic():
                row.revoked_at = now
                row.save(update_fields=["revoked_at"])
                audit.record(user, "staff_invitation.revoked", makerspace=row.makerspace, target=row,
                             meta={"reason": "account_secured"})
                ended += 1
        except Exception:  # a space that is being moved: ``security_not_me_left`` keeps it dead
            logger.exception("not_me_invitation_not_ended", extra={"invitation_id": row.pk})
    return ended


def _revoke(rows, also, now):
    ended = 0
    for pk in list(rows.values_list("pk", flat=True)):  # one space's refusal must not keep the others alive
        try:
            with transaction.atomic():
                ended += rows.filter(pk=pk).update(revoked_at=now, **also)
        except DatabaseError:
            # A space that is being moved refuses writes. Securing the account must not wait for it.
            logger.exception("not_me_link_not_ended", extra={"model": rows.model._meta.label})
    return ended


def _cancel_merges(user, now):
    from apps.accounts.account_merge_proofs import OPEN
    from apps.accounts.models import AccountMergeIntent as Intent

    Intent.objects.filter(Q(survivor=user) | Q(source=user), state__in=OPEN).update(
        state=Intent.State.CANCELLED, cancelled_at=now, survivor_code_digest="", source_code_digest="")
