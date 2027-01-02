"""Booking submission receipts, accessed under the bookable resource lock."""

from rest_framework.exceptions import NotFound

from apps.hardware_requests.submission_idempotency import IdempotencyKeyReused

from .models_booking import Booking, BookingSubmission


def recorded_result(space, submission):
    if submission is None:
        return None
    receipt = BookingSubmission.objects.filter(space=space, key=submission.key).first()
    if receipt is None:
        return None
    if receipt.payload_digest != submission.payload:
        raise IdempotencyKeyReused()
    return receipt.result


def save_result(space, submission, result):
    if submission is not None:
        BookingSubmission.objects.create(space=space, key=submission.key,
                                         payload_digest=submission.payload, result=result)


def replay_booking(space, submission, member):
    result = recorded_result(space, submission)
    if result is None:
        return None
    booking = Booking.objects.filter(space=space, pk=result["booking_id"]).first()
    if booking is None or booking.member_id != getattr(member, "pk", None):
        raise NotFound()
    if member is not None:
        from .access import require_booking_account

        require_booking_account(member, space.makerspace)
    booking._submission_replayed = True
    return booking


def matching_pending(booking, event_id):
    from apps.machines.event_use import event_summary, with_event

    rows = Booking.objects.filter(space=booking.space, member_id=booking.member_id,
                                  starts_at=booking.starts_at, ends_at=booking.ends_at,
                                  status=Booking.Status.PENDING, replaces_id=None)
    from .models_organization import BookingOrganizationLink
    rows = rows.exclude(pk__in=BookingOrganizationLink.objects.filter(
        booking__space=booking.space).values("booking_id"))
    fields = ("name", "email", "phone", "note", "custom_answers")
    for prior in with_event(rows):
        if (event_summary(prior) or {}).get("id") == event_id and all(
                getattr(prior, field) == getattr(booking, field) for field in fields):
            prior._submission_replayed = True
            return prior
    return None
