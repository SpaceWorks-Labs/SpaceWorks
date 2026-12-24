"""What a way in leaves behind outside the account when "This wasn't me" is used: calendar links, browsers that
get the person's alerts, and an account merge in progress (``account_access_kinds`` lists every kind).

A calendar link is read without signing in, so signing out does not end it. It goes when it was made or renewed
since the earliest open alert; an older one stays, or every honest calendar would go silent. A browser keeps no
time of its last opt-in, so all of them go, as phones that get push messages do.
"""

import logging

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


def count(user, since):
    """What ``end`` would switch off. Reads only."""
    return {"calendar_links": sum(rows.count() for rows, _also in _calendars(user, since)),
            "browser_alerts": sum(rows.count() for rows, _also in _browsers(user))}


def end(user, since):
    """Switch them off for a locked ``user``. The caller audits the counts (``auth.not_me_used``)."""
    now = timezone.now()
    _cancel_merges(user, now)
    return {"calendar_links": sum(_revoke(*item, now) for item in _calendars(user, since)),
            "browser_alerts": sum(_revoke(*item, now) for item in _browsers(user))}


def _revoke(rows, also, now):
    try:
        with transaction.atomic():
            return rows.update(revoked_at=now, **also)
    except DatabaseError:
        # A space that is being moved refuses writes. Securing the account must not wait for it.
        logger.exception("not_me_link_not_ended", extra={"model": rows.model._meta.label})
        return 0


def _cancel_merges(user, now):
    from apps.accounts.account_merge_proofs import OPEN
    from apps.accounts.models import AccountMergeIntent as Intent

    Intent.objects.filter(Q(survivor=user) | Q(source=user), state__in=OPEN).update(
        state=Intent.State.CANCELLED, cancelled_at=now, survivor_code_digest="", source_code_digest="")
