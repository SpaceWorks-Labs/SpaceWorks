"""Bounded weekly staff bookings; each occurrence uses the ordinary locked workflow."""

from django.utils.translation import gettext
from datetime import datetime, timedelta, timezone as dt_timezone
from zoneinfo import ZoneInfo

from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework.exceptions import ValidationError

from apps.bookings.exceptions import BookingConflict, BookingInvalidTransition
from apps.bookings.services_bookings import create_booking, _locked_space
from apps.bookings.submission_replay import recorded_result, save_result
from apps.makerspaces.local_time import _wall_bound, to_local
from apps.makerspaces.platform import feature_enabled


@transaction.atomic
def create_recurring_bookings(space, *, actor, starts_at, ends_at, count, interval_weeks=1, submission=None, **values):
    from apps.makerspaces.guards import require_module_locked
    locked = _locked_space(space.pk)
    locked.makerspace = require_module_locked(locked.makerspace, 'bookings')
    from .booking_authority import require
    require(actor, locked, "manage_reservations")
    if not feature_enabled(locked.makerspace, 'bookings.recurring'):
        # #183B: the route exists only for this switch, so off leaves no surface (404).
        from apps.makerspaces.guards import feature_off
        raise feature_off('bookings.recurring', gettext('Recurring bookings are disabled.'))
    replay = recorded_result(locked, submission)
    if replay is not None:
        return [{**row, "starts_at": parse_datetime(row["starts_at"]), "ends_at": parse_datetime(row["ends_at"])}
                for row in replay]
    if not locked.is_active:  # 1190(4): refuse up front rather than 200 with every occurrence a conflict
        raise BookingInvalidTransition(gettext('Inactive spaces cannot accept bookings.'), code='space_inactive')
    if type(count) is not int or not 2 <= count <= 52 or type(interval_weeks) is not int or not 1 <= interval_weeks <= 12:
        raise ValidationError({'count': gettext('Use 2–52 occurrences, spaced 1–12 weeks apart.')})
    if (count - 1) * interval_weeks > 52:
        raise ValidationError({'count': gettext('The last occurrence must be within 52 weeks.')})
    if timezone.is_naive(starts_at) or timezone.is_naive(ends_at):
        raise ValidationError({'starts_at': gettext('Datetime must include a timezone offset.')})
    try:
        ends_at + timedelta(weeks=(count - 1) * interval_weeks, days=1)
    except OverflowError:
        raise ValidationError({'ends_at': gettext('Series exceeds the supported calendar range.')})
    local = to_local(locked.makerspace, starts_at)
    zone = ZoneInfo(locked.makerspace.timezone)
    duration = ends_at.astimezone(dt_timezone.utc) - starts_at.astimezone(dt_timezone.utc)
    if duration <= timedelta(0):
        raise ValidationError({'ends_at': gettext('End must follow start.')})
    result = []
    for index in range(count):
        wall = datetime.combine(local.date() + timedelta(weeks=index * interval_weeks), local.time().replace(tzinfo=None))
        # The first occurrence is the instant the caller chose, also in a repeated autumn hour.
        start = starts_at.astimezone(dt_timezone.utc) if index == 0 else _wall_bound(zone, wall)
        end = start + duration
        item = {'occurrence': index + 1, 'starts_at': start, 'ends_at': end}
        if start.astimezone(zone).replace(tzinfo=None) != wall:
            result.append({**item, 'booking_id': None, 'status': 'conflict', 'detail': 'This local time does not exist after the clock change.'})
            continue
        try:
            # Each create has a savepoint, so a conflict rolls back its charge/audit only.
            booking = create_booking(locked, actor=actor, starts_at=start, ends_at=end, defer_notice=True, **values)
        except (BookingConflict, BookingInvalidTransition, ValidationError) as exc:
            # A conflict's own message (a machine under repair is also an APIException with a dict detail).
            detail = str(exc) if isinstance(exc, BookingConflict) else str(getattr(exc, 'detail', exc))
            result.append({**item, 'booking_id': None, 'status': 'conflict', 'detail': detail})
        else:
            result.append({**item, 'booking_id': booking.pk, 'status': booking.status, 'detail': ''})
    from apps.audit import services as audit
    audit.record(actor, 'booking.recurrence_created', makerspace=locked.makerspace, target=locked,
                 meta={'requested_count': count, 'created_count': sum(row['booking_id'] is not None for row in result)})
    if submission is not None:
        save_result(locked, submission, [
            {**row, "starts_at": row["starts_at"].isoformat(), "ends_at": row["ends_at"].isoformat()} for row in result
        ])
    return result
