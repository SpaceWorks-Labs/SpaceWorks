"""Member-card issuance report (X27): counts only, no person appears.

Active cards, members without a card, and -- over the period -- cards issued (by hand and
automatically), reissued, revoked and emailed, public card checks (the daily aggregate)
and open "photo needs update" requests.
"""
from datetime import timedelta

from django.utils import timezone

from apps.makerspaces.local_time import local_day_bounds, to_local
from apps.makerspaces.models import Makerspace
from apps.operations.report_date_ranges import CalendarDateRange, range_days
from apps.operations.report_member_scope import member_ids, scope_meta
from apps.operations.report_types import ReportResult

FIELDS = ("metric", "value")


def _this_month(makerspace_id, now):
    """With no dates asked for: from the first of the SPACE's month to now, in its own days."""
    space = Makerspace.objects.get(pk=makerspace_id)
    today = to_local(space, now).date()
    first = today.replace(day=1)
    bounds = (to_local(space, local_day_bounds(space, first)[0]), to_local(space, now))
    return CalendarDateRange(bounds, labels=(first, today + timedelta(days=1)))


def build_card_issuance(makerspace_id, *, limit=None, date_range=None, now=None, actor=None, grain=None):
    from apps.audit.models import AuditLog
    from apps.card_designs.models import CardPhotoRequest, CardVerifyCheckDay
    from apps.makerspaces.models import MakerspaceMembership, MemberCard
    now = now or timezone.now()
    ids = member_ids(actor, makerspace_id)  # decision 963
    window = date_range or _this_month(makerspace_id, now)
    start, end = window
    first_day, end_day = range_days(window)  # the dates asked for, never the UTC day of a local midnight
    cards = MemberCard.objects.filter(makerspace_id=makerspace_id)
    active = cards.filter(revoked_at__isnull=True, membership__isnull=False)
    carded = active.values_list("membership_id", flat=True)
    members = MakerspaceMembership.objects.filter(makerspace_id=makerspace_id, status="active",
                                                  member_number__isnull=False)
    photo_requests = CardPhotoRequest.objects.filter(
        makerspace_id=makerspace_id, member_card__isnull=False, resolved_at__isnull=True)
    if ids is not None:
        cards, active = cards.filter(membership_id__in=ids), active.filter(membership_id__in=ids)
        carded = active.values_list("membership_id", flat=True)
        members = members.filter(pk__in=ids)
        photo_requests = photo_requests.filter(member_card__membership_id__in=ids)
    logs = AuditLog.objects.filter(makerspace_id=makerspace_id)
    if start is not None:
        logs = logs.filter(created_at__gte=start)
    if end is not None:
        logs = logs.filter(created_at__lt=end)
    if ids is not None:
        # Card events and public check-day totals are space-wide ledgers with no member in scope to count.
        logs = logs.none()

    def count(action):
        return logs.filter(action=action).count()

    checks = CardVerifyCheckDay.objects.filter(makerspace_id=makerspace_id)
    if ids is not None:
        checks = checks.none()
    checks = checks if first_day is None else checks.filter(day__gte=first_day)
    checks = checks if end_day is None else checks.filter(day__lt=end_day)  # the end day is exclusive
    rows = [
        {"metric": "active_cards", "value": active.count()},
        {"metric": "members_without_card", "value": members.exclude(pk__in=carded).count()},
        {"metric": "issued", "value": count("member_card.issued")},
        {"metric": "auto_issued", "value": count("member_card.auto_issued")},
        {"metric": "reissued", "value": count("member_card.reissued")},
        {"metric": "revoked", "value": count("member_card.revoked")},
        {"metric": "emailed", "value": count("member_card.emailed")},
        {"metric": "public_checks", "value": sum(row.count for row in checks)},
        {"metric": "open_photo_requests", "value": photo_requests.count()},
    ]
    return ReportResult(FIELDS, rows if limit is None else rows[:limit], {
        **scope_meta(ids), "period_start": start.isoformat() if start else None,
        "period_end": end.isoformat() if end else None,
        "definition": "Member cards in counts: nothing here names a person."})
