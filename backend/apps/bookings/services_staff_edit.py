"""Purpose-limited staff edits; transitions and money use their named services."""

from django.utils.translation import gettext
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.forms_schema.validation import validate_answers

from . import booking_authority
from .admission import require_feature, validate_admission
from .exceptions import BookingInvalidTransition
from .services_bookings import _audit, _locked_booking, _refresh
from .services_schedule import member_can_cancel
from .services_arrival_policy import require_no_arrival
from apps.bookings.constants import LIVE_BOOKING_STATUSES


@transaction.atomic
def edit_booking_details(booking, *, actor, **changes):
    space, locked = _locked_booking(booking)
    booking_authority.require(actor, space, "manage_reservations")
    require_feature(space, "bookings.staff_tools")
    if locked.status not in LIVE_BOOKING_STATUSES:
        raise BookingInvalidTransition(gettext("Only pending or confirmed bookings can be edited."), code="booking_not_editable")
    require_no_arrival(locked)
    unknown = set(changes) - {"note", "custom_answers"}
    if unknown or not changes:
        raise ValidationError({key: "This field cannot be edited." for key in sorted(unknown)}
                              or {"detail": gettext("Provide a note or custom answers.")})
    if "note" in changes:
        note = changes["note"]
        if not isinstance(note, str) or len(note) > 5000:
            raise ValidationError({"note": gettext("Must be a string of at most 5000 characters.")})
        locked.note = note.strip()
    if "custom_answers" in changes:
        locked.custom_answers = validate_answers(space.custom_form, changes["custom_answers"])
    locked.save(update_fields=sorted(changes))
    _audit(space, actor, "booking.details_edited", locked, {"changed_fields": sorted(changes)})
    return _refresh(locked)


def move_locked_booking(space, locked, *, actor, starts_at, ends_at, now, price_confirmation=None, staff=False):
    """Used by staff and owner moves, with one clock for both cutoff comparisons.

    Arrival checks and credential rotation share the resource/booking lock and
    the admission clock, so staff and owner moves enforce the same policy.
    """
    locked.space = space
    locked._arrival_clock = now
    if locked.status in ("rejected", "cancelled", "completed", "no_show"):  # 1147/1190: the state decides before the cutoff
        raise BookingInvalidTransition(gettext("Terminal bookings cannot be rescheduled."), code="booking_terminal")
    require_no_arrival(locked)
    if not member_can_cancel(locked, now=now):
        raise BookingInvalidTransition(gettext("The booking reschedule cutoff has passed."), code="reschedule_cutoff_passed")
    if locked.member_id is None:
        raise BookingInvalidTransition(gettext("An active booking owner is required to move a reservation."), code="booking_owner_inactive")
    old_start, old_end = locked.starts_at, locked.ends_at
    locked.starts_at, locked.ends_at = starts_at, ends_at
    validate_admission(space, locked, now=now, actor=actor, check_conflict=True)
    if starts_at <= now + timedelta(hours=space.cancellation_cutoff_hours):
        raise ValidationError({"starts_at": gettext("New time must be after the reschedule cutoff.")})
    if not staff:  # decision 977: an owner's new time passes "Who can use", as a new booking does
        from apps.groupings.eligibility import require as require_eligible
        require_eligible(locked.member, space.makerspace, "booking", f"room:{space.pk}",
                         {"starts_at": starts_at, "purpose": "event"})
    locked.calendar_sequence += 1
    locked.calendar_updated_at = now
    locked.save(update_fields=["starts_at", "ends_at", "calendar_sequence", "calendar_updated_at"])
    from .booking_move_hours import retake_hours_for_move  # decisions 226(d), 2186
    money = retake_hours_for_move(space, locked, actor=actor, old_window=(old_start, old_end),
                                  staff=staff, price_confirmation=price_confirmation)
    _audit(space, actor, "booking.rescheduled", locked, {
        "old_starts_at": old_start.isoformat(), "old_ends_at": old_end.isoformat(),
        "starts_at": starts_at.isoformat(), "ends_at": ends_at.isoformat(), **money,
    })
    from .notifications import notify_booking_status
    notify_booking_status(locked, "confirmed" if locked.status == "confirmed" else "created")
    from .event_link_notices import booking_changed
    booking_changed(locked, "moved")
    result = _refresh(locked)
    if money.get("money") == "left_for_staff":  # decision 2222: the staff screen says the old price stands
        result.price_left_standing = {key: money[key] for key in ("old_price", "new_price", "currency")}
    return result


def edit_booking_time(booking, *, actor, starts_at, ends_at, price_confirmation=None):
    from .booking_move_money import CheckoutMustClose, close_for_move, release_closed_link, with_closed_rail

    values = dict(actor=actor, starts_at=starts_at, ends_at=ends_at, price_confirmation=price_confirmation)
    try:
        return _edit_booking_time(booking, **values)
    except CheckoutMustClose as needed:
        rail = close_for_move(needed.payment_id)
        try:
            with with_closed_rail(rail):
                return _edit_booking_time(booking, **values)
        finally:  # a refused or charge-keeping retry must not leave the closed page on the charge
            release_closed_link(rail, actor)


@transaction.atomic
def _edit_booking_time(booking, *, actor, starts_at, ends_at, price_confirmation):
    space, locked = _locked_booking(booking)
    booking_authority.require(actor, space, "manage_reservations")
    require_feature(space, "bookings.staff_tools")
    return move_locked_booking(space, locked, actor=actor, starts_at=starts_at, ends_at=ends_at,
                               now=timezone.now(), price_confirmation=price_confirmation, staff=True)
