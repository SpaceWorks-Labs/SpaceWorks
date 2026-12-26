"""Guest passes against their registrations and events, for the hooks that failed or never ran.

Issue, revoke and rewindow run after the commit (`guest_pass_registration`, `guest_pass_event_changes`); the
hourly guest-pass sweep calls this for one space. Kept passes (holder checked in or holding items) are
skipped quietly: the hook audited them, and this pass must not repeat that every hour.
"""
import logging
import re
from datetime import timedelta

from django.utils import timezone

from .guest_pass_adapter import CANCEL_REASON, FEATURE, ensure_event_pass, operation_id

logger = logging.getLogger(__name__)
LOOKBACK = timedelta(days=7)
KEY = re.compile(r"^event-(\d+)-reg-(\d+)")


def reconcile_space(space, *, now=None, limit=200):
    """How many passes were revoked, moved or issued."""
    from apps.makerspaces.platform import feature_enabled

    if not feature_enabled(space, FEATURE):
        return 0
    now = now or timezone.now()
    return _correct_live(space) + _issue_missing(space, now=now, limit=limit)


def _correct_live(space):
    from apps.makerspaces.guest_pass_issue import event_window
    from apps.makerspaces.guest_pass_lifecycle import revoke_pass
    from apps.makerspaces.models import GuestPass

    from .guest_pass_event_changes import _revoke, _rewindow
    from .guest_pass_registration import _checked_in, _holds_items
    from .models import EventRegistration

    done = 0
    for guest_pass in GuestPass.objects.filter(
            makerspace=space, kind=GuestPass.Kind.EVENT, status__in=GuestPass.LIVE_STATUSES).order_by("pk"):
        key = KEY.match(guest_pass.operation_id or "")
        registration = key and EventRegistration.objects.select_related("event__makerspace").filter(
            pk=key[2], event_id=key[1]).first()
        if not registration:
            continue
        event = registration.event
        cancelled = event.status == "cancelled"
        dropped = registration.status == EventRegistration.Status.CANCELLED
        moved = (guest_pass.valid_from, guest_pass.valid_until) != event_window(
            event.starts_at, event.ends_at or event.starts_at, event.equipment_return_hours)
        if not (cancelled or dropped or moved) or _checked_in(guest_pass) or _holds_items(guest_pass):
            continue
        try:
            if cancelled:
                done += bool(_revoke(event, guest_pass))
            elif dropped:
                done += bool(revoke_pass(None, guest_pass, reason=CANCEL_REASON))
            else:
                done += bool(_rewindow(event, guest_pass))
        except Exception:
            logger.exception("event_guest_pass_reconcile_failed", extra={"registration_id": registration.pk})
    return done


def _issue_missing(space, *, now, limit):
    from apps.makerspaces.models import GuestPass, MakerspaceMembership

    from .models import Event, EventRegistration

    members = MakerspaceMembership.objects.filter(makerspace=space, status="active").values("user_id")
    rows = EventRegistration.objects.filter(
        event__makerspace=space, event__status=Event.Status.PUBLISHED, event__ends_at__gt=now,
        status=EventRegistration.Status.REGISTERED, member__isnull=False, created_at__gte=now - LOOKBACK,
    ).exclude(member_id__in=members).order_by("-pk")
    held = set(GuestPass.objects.filter(makerspace=space, kind=GuestPass.Kind.EVENT).values_list(
        "operation_id", flat=True))
    done = 0
    for pk, event_id in rows.values_list("pk", "event_id")[:limit]:
        if operation_id(event_id, pk) not in held:
            done += ensure_event_pass(pk) is not None
    return done
