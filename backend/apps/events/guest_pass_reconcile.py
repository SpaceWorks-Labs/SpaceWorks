"""Guest passes against their registrations and events, for the hooks that failed or never ran.

Issue, revoke and rewindow run after the commit (`guest_pass_registration`, `guest_pass_event_changes`); the
hourly guest-pass sweep calls this for one space. Kept passes (holder checked in or holding items) are
skipped quietly: the hook audited them, and this pass must not repeat that every hour.

A pass names its registration in `operation_id`, and a move keeps the ids of the old server there. So only
passes and registrations made since the space is here count, and both must be of this space and one person.
"""
import logging
import re
from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.core.lock_order import lock_makerspaces

from .guest_pass_adapter import CANCEL_REASON, FEATURE, TRANSFER_REASON, ensure_event_pass, operation_id

logger = logging.getLogger(__name__)
LOOKBACK = timedelta(days=7)
KEY = re.compile(r"^event-(\d+)-reg-(\d+)")


def reconcile_space(space, *, now=None, limit=200):
    """How many passes were revoked, moved or issued."""
    from apps.makerspaces.platform import feature_enabled

    if not feature_enabled(space, FEATURE):
        return 0
    from apps.tenant_migration.space_history import here_since

    now = now or timezone.now()
    here = here_since(space)
    since = now - LOOKBACK if here is None else max(now - LOOKBACK, here)
    return _correct_live(space, here) + _issue_missing(space, now=now, since=since, limit=limit)


def _correct_live(space, here):
    from apps.makerspaces.models import GuestPass

    rows = GuestPass.objects.filter(makerspace=space, kind=GuestPass.Kind.EVENT, status__in=GuestPass.LIVE_STATUSES)
    if here is not None:
        rows = rows.filter(created_at__gte=here)
    done = 0
    for pk in list(rows.order_by("pk").values_list("pk", flat=True)):
        try:
            done += _correct(space, pk)
        except Exception:
            logger.exception("event_guest_pass_reconcile_failed", extra={"guest_pass_id": pk})
    return done


@transaction.atomic
def _correct(space, pass_id):
    """One pass, read under the space lock that every registration and event change takes."""
    from apps.makerspaces.guest_pass_issue import event_window
    from apps.makerspaces.guest_pass_lifecycle import revoke_pass
    from apps.makerspaces.models import GuestPass

    from .guest_pass_event_changes import _revoke, _rewindow
    from .guest_pass_registration import _checked_in, _holds_items
    from .models import EventRegistration

    lock_makerspaces((space.pk,), role="write", serialize=True)
    guest_pass = GuestPass.objects.filter(
        pk=pass_id, makerspace=space, status__in=GuestPass.LIVE_STATUSES).first()
    key = KEY.match(guest_pass.operation_id or "") if guest_pass else None
    registration = key and EventRegistration.objects.select_related("event__makerspace").filter(
        pk=key[2], event_id=key[1], event__makerspace=space, member_id=guest_pass.holder_id).first()
    if not registration:
        return False
    event = registration.event
    cancelled = event.status == "cancelled"
    dropped = registration.status == EventRegistration.Status.CANCELLED
    moved = (guest_pass.valid_from, guest_pass.valid_until) != event_window(
        event.starts_at, event.ends_at or event.starts_at, event.equipment_return_hours)
    if not (cancelled or dropped or moved) or _checked_in(guest_pass) or _holds_items(guest_pass):
        return False
    if cancelled:
        return bool(_revoke(event, guest_pass))
    if dropped:
        return bool(revoke_pass(None, guest_pass, reason=CANCEL_REASON))
    return bool(_rewindow(event, guest_pass))


def _taken_back_by_staff(space, now):
    """Holders of a pass that did not end by itself: whatever it was for, no new one is issued behind staff's back."""
    from apps.makerspaces.models import GuestPass

    return GuestPass.objects.filter(
        makerspace=space, kind=GuestPass.Kind.EVENT, status=GuestPass.Status.REVOKED, valid_until__gt=now,
    ).exclude(Q(revoked_by__isnull=True) & Q(revoked_reason__in=(CANCEL_REASON, TRANSFER_REASON))).values("holder_id")


def _without_pass(space, *, now, since):
    """Registrations that may get a pass by themselves."""
    from apps.makerspaces.models import MakerspaceMembership

    from .models import Event, EventRegistration

    members = MakerspaceMembership.objects.filter(makerspace=space, status="active").values("user_id")
    return EventRegistration.objects.filter(
        event__makerspace=space, event__status=Event.Status.PUBLISHED, event__ends_at__gt=now,
        status=EventRegistration.Status.REGISTERED, member__isnull=False, created_at__gte=since,
    ).exclude(member_id__in=members).exclude(
        member_id__in=_taken_back_by_staff(space, now)).order_by("-pk")


def _issue_missing(space, *, now, since, limit):
    from apps.makerspaces.models import GuestPass
    from apps.operations.cloud_jobs import rotation

    rows = _without_pass(space, now=now, since=since)
    held = set(GuestPass.objects.filter(makerspace=space, kind=GuestPass.Kind.EVENT).values_list(
        "operation_id", flat=True))
    # The limit counts registrations still missing a pass: held ones must not use it up.
    missing = [pk for pk, event_id in rows.values_list("pk", "event_id") if operation_id(event_id, pk) not in held]
    # In turn: registrations that can never get one (visit cap, restricted account) must not hold back the others.
    turn = rotation.take(rows.filter(pk__in=missing), f"event-guest-passes:{space.pk}", limit)
    return sum(_issue(rows, space, pk) for pk in turn)


@transaction.atomic
def _issue(rows, space, registration_id):
    """Asked again under the space lock: the place may be gone, or staff may have taken the pass back since."""
    lock_makerspaces((space.pk,), role="write", serialize=True)
    return rows.filter(pk=registration_id).exists() and ensure_event_pass(registration_id) is not None
