from django.utils.translation import gettext
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from rest_framework import serializers

from apps.audit import services as audit
from apps.makerspaces.local_time import add_local_days
from apps.bookings.exceptions import BookingInvalidTransition
from apps.bookings.models import BookableSpace
from apps.bookings.services_bookings import _locked_space


RULE_FIELDS = frozenset({
    'min_booking_duration_minutes',
    'max_booking_duration_minutes',
    'booking_lead_time_minutes',
    'max_booking_advance_days',
    'approval_mode',
    'buffer_before_minutes',
    'buffer_after_minutes',
    'cancellation_cutoff_hours',
})

# Upper bounds keep any accepted rule value evaluable without overflowing
# ``timedelta``/``datetime`` addition when enforce_booking_rules adds the lead
# window or the advance window to ``now`` (the DB/serializer alone would allow
# up to 2**31-1, which overflows). Generous operator maxima, not tight limits.
MAX_DURATION_MINUTES = 60 * 24 * 30  # 30 days
MAX_LEAD_MINUTES = 60 * 24 * 365  # 1 year
MAX_ADVANCE_DAYS = 3650  # 10 years


def enforce_booking_rules(space, starts_at, ends_at, now, *, check_request_window=True):
    from apps.bookings.services_schedule import enforce_opening_hours

    duration = ends_at - starts_at
    if duration < timedelta(minutes=space.min_booking_duration_minutes):
        raise serializers.ValidationError({
            'ends_at': (
                gettext('Booking must be at least {min_booking_duration_minutes} minutes long.').format(min_booking_duration_minutes=space.min_booking_duration_minutes)
            )
        })
    if duration > timedelta(minutes=space.max_booking_duration_minutes):
        raise serializers.ValidationError({
            'ends_at': (
                gettext('Booking cannot exceed {max_booking_duration_minutes} minutes.').format(max_booking_duration_minutes=space.max_booking_duration_minutes)
            )
        })
    if check_request_window and starts_at < now + timedelta(minutes=space.booking_lead_time_minutes):
        raise serializers.ValidationError({
            'starts_at': (
                gettext('Booking must start at least {booking_lead_time_minutes} minutes from now.').format(booking_lead_time_minutes=space.booking_lead_time_minutes)
            )
        })
    if check_request_window and starts_at > add_local_days(space.makerspace, now, space.max_booking_advance_days):
        raise serializers.ValidationError({
            'starts_at': (
                gettext('Booking cannot start more than {max_booking_advance_days} days from now.').format(max_booking_advance_days=space.max_booking_advance_days)
            )
        })
    # Calendar traversal must be bounded by the cheap duration/advance checks.
    enforce_opening_hours(space, starts_at, ends_at)


@transaction.atomic
def update_booking_rules(space, *, actor, **changes):
    unknown = set(changes) - RULE_FIELDS
    if unknown:
        raise serializers.ValidationError({
            field: 'This field cannot be updated.'
            for field in sorted(unknown)
        })

    locked = _locked_space(space.pk)
    from .booking_authority import require_tenant
    # Booking rules belong to the bookings area: the built-in Booking Manager edits them.
    require_tenant(actor, locked.makerspace)
    if not locked.is_active:
        raise BookingInvalidTransition(gettext("Inactive spaces cannot be updated."), code="space_inactive")

    for field, value in changes.items():
        setattr(locked, field, value)

    for field, maximum in (
        ('buffer_before_minutes', 1440), ('buffer_after_minutes', 1440),
        ('cancellation_cutoff_hours', 8760),
    ):
        value = getattr(locked, field)
        if type(value) is not int or not 0 <= value <= maximum:
            raise serializers.ValidationError({field: gettext('Must be between 0 and {maximum}.').format(maximum=maximum)})

    if locked.min_booking_duration_minutes < 1:
        raise serializers.ValidationError({
            'min_booking_duration_minutes': gettext('Must be at least 1 minute.')
        })
    if locked.max_booking_duration_minutes < 1:
        raise serializers.ValidationError({
            'max_booking_duration_minutes': gettext('Must be at least 1 minute.')
        })
    if (
        locked.max_booking_duration_minutes
        < locked.min_booking_duration_minutes
    ):
        raise serializers.ValidationError({
            'max_booking_duration_minutes': (
                gettext('Maximum duration cannot be below the minimum.')
            )
        })
    if locked.min_booking_duration_minutes > MAX_DURATION_MINUTES:
        raise serializers.ValidationError({
            'min_booking_duration_minutes': (
                gettext('Cannot exceed {MAX_DURATION_MINUTES} minutes.').format(MAX_DURATION_MINUTES=MAX_DURATION_MINUTES)
            )
        })
    if locked.max_booking_duration_minutes > MAX_DURATION_MINUTES:
        raise serializers.ValidationError({
            'max_booking_duration_minutes': (
                gettext('Cannot exceed {MAX_DURATION_MINUTES} minutes.').format(MAX_DURATION_MINUTES=MAX_DURATION_MINUTES)
            )
        })
    if locked.booking_lead_time_minutes < 0:
        raise serializers.ValidationError({
            'booking_lead_time_minutes': gettext('Cannot be negative.')
        })
    if locked.booking_lead_time_minutes > MAX_LEAD_MINUTES:
        raise serializers.ValidationError({
            'booking_lead_time_minutes': (
                gettext('Cannot exceed {MAX_LEAD_MINUTES} minutes.').format(MAX_LEAD_MINUTES=MAX_LEAD_MINUTES)
            )
        })
    if locked.max_booking_advance_days < 1:
        raise serializers.ValidationError({
            'max_booking_advance_days': gettext('Must be at least 1 day.')
        })
    if locked.max_booking_advance_days > MAX_ADVANCE_DAYS:
        raise serializers.ValidationError({
            'max_booking_advance_days': (
                gettext('Cannot exceed {MAX_ADVANCE_DAYS} days.').format(MAX_ADVANCE_DAYS=MAX_ADVANCE_DAYS)
            )
        })
    if locked.approval_mode not in BookableSpace.ApprovalMode.values:
        raise serializers.ValidationError({
            'approval_mode': gettext('Invalid approval mode.')
        })

    if {'buffer_before_minutes', 'buffer_after_minutes'} & set(changes):
        from apps.bookings.services_schedule import validate_buffer_change

        validate_buffer_change(locked, now=timezone.now())

    if changes:
        locked.save(update_fields=[*sorted(changes), 'updated_at'])
    audit.record(
        actor,
        'booking.space_rules_updated',
        makerspace=locked.makerspace,
        target=locked,
        meta={'changed_fields': sorted(changes)},
    )
    locked.refresh_from_db()
    return locked
