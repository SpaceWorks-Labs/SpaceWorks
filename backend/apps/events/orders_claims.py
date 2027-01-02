"""Claiming a seat: the only way an order seat becomes a registration (release 2 L6, G27).

The attendee signs in -- with the email address the seat names, verified -- and presents
the claim token from their invite. The seat then becomes their registration through the
ordinary `register()` service (audience, form answers, waivers, duplicates, credentials,
calendar and notices all apply), inside `orders_context.filling_seat`, so it carries no
charge of its own and keeps the ticket type the buyer paid for. Nobody is ever
registered without an account (#71).
"""

from django.utils.translation import gettext
from django.utils import timezone

from apps.audit.services import record

from .exceptions import DuplicateRegistration
from .models import EventOrder, EventOrderSeat
from .orders_attendees import token_digest
from .orders_context import filling_seat
from .orders_errors import OrderRefused, held_after_refusal
from .orders_money_back import money_back
from .services_write_boundary import event_write
from .transfer_recipient import prepared_answers

REGISTRATION_KEYS = ("custom_answers", "form_payload", "host_waiver_id", "host_waiver_version",
                     "host_waiver_accepted", "inline_forms")


def fill_seat(seat, *, member, actor, **values):
    """Turn a locked, unclaimed, paid seat into `member`'s registration (caller holds the boundary)."""
    from .services_registration import register
    # of=("self",): line.ticket_type is nullable, and Postgres refuses FOR UPDATE across an outer join.
    seat = (EventOrderSeat.objects.select_for_update(of=("self",)).select_related("order", "line__ticket_type")
            .get(pk=seat.pk))
    if seat.status != EventOrderSeat.Status.UNCLAIMED or seat.order.status != EventOrder.Status.PAID:
        raise OrderRefused("claim_invalid", gettext("This place has already been claimed or was cancelled."))
    if money_back(seat):
        raise OrderRefused("place_refunded", gettext(
            "The money for this place was given back, so it cannot be taken any more. Ask the event team."))
    with filling_seat(seat):
        try:
            registration = register(seat.event, member=member, actor=actor,
                                    ticket_type_id=seat.line.ticket_type_id,
                                    **{key: values[key] for key in REGISTRATION_KEYS if key in values})
        except DuplicateRegistration:
            raise OrderRefused("already_registered", gettext("You already have a place at this event.")) from None
    seat.registration, seat.status, seat.claimed_at = registration, EventOrderSeat.Status.CLAIMED, timezone.now()
    seat.attendee_email = (member.email or seat.attendee_email).strip().lower()
    # The link keeps its digest: every use of it checks the status, and its taker may repeat a lost answer (`open_claim`).
    seat.seating_problem = ""
    seat.save(update_fields=["registration", "status", "claimed_at", "attendee_email", "seating_problem"])
    record(actor, "event.seat_claimed", makerspace=seat.makerspace, target=seat.order,
           meta={"order_id": seat.order_id, "seat_id": seat.pk, "registration_id": registration.pk})
    return registration


def find_claim(token):
    seat = (EventOrderSeat.objects.select_related("order__buyer", "event__makerspace", "line__ticket_type")
            .filter(claim_token_digest=token_digest(token), status=EventOrderSeat.Status.UNCLAIMED,
                    order__status=EventOrder.Status.PAID).exclude(attendee_email="").first() if token and len(str(token)) <= 128 else None)
    if seat is None:
        raise OrderRefused("claim_invalid", gettext("This claim link is not valid any more."))
    return seat


def open_claim(token, user):
    """The seat this link still offers, or the one `user` already took through it (a retry after a lost answer)."""
    try:
        return find_claim(token)
    except OrderRefused:
        taken = (EventOrderSeat.objects.select_related("order__buyer", "event__makerspace", "line__ticket_type", "registration")
                 .filter(claim_token_digest=token_digest(token), status=EventOrderSeat.Status.CLAIMED,
                         registration__member=user).first() if token and len(str(token)) <= 128 else None)
        if taken is None:
            raise
        return taken


def require_claim_standing(seat, user, *, claim_token_digest=None, buyer_owned=False):
    """Only metadata establishes bearer/buyer standing; addresses remain private."""
    import secrets
    if not (seat.status == EventOrderSeat.Status.UNCLAIMED and seat.order.status == EventOrder.Status.PAID
            and (buyer_owned and seat.order.buyer_id == user.pk
                 or claim_token_digest and secrets.compare_digest(seat.claim_token_digest, claim_token_digest))):
        raise OrderRefused("claim_invalid", gettext("This claim link is not valid any more."))


def require_claimant(seat, user):
    email = (user.email or "").strip().lower()
    if not email or not getattr(user, "email_verified_at", None) or email != seat.attendee_email.strip().lower():
        raise OrderRefused("claim_email_mismatch",
                           gettext("Sign in with the verified email address this ticket was sent to."))


def claim(token, *, user, values=None):
    from .orders_seating import noting_problem
    seat = open_claim(token, user)
    if seat.status == EventOrderSeat.Status.CLAIMED:
        return seat.registration
    try:
        with noting_problem(seat, user), prepared_answers(seat.event, user, values or {}):
            return _claim(seat.event, member=user, actor=user, seat_id=seat.pk, values=values or {},
                          claim_token_digest=token_digest(token))
    except OrderRefused:
        held = held_after_refusal(open_claim, token, user, EventOrderSeat.Status.CLAIMED)
        if held is None:
            raise
        return held


@event_write
def _claim(event, *, member, actor, seat_id, values, claim_token_digest=None, buyer_owned=False):
    from .feature_gates import require_feature
    require_feature(event, "events.orders")
    seat = EventOrderSeat.objects.select_for_update().select_related("order").get(pk=seat_id, event=event)
    require_claim_standing(seat, actor, claim_token_digest=claim_token_digest, buyer_owned=buyer_owned)
    from .registration_access import require_registration_access
    require_registration_access(event, actor)
    if not buyer_owned:  # the emailed-address check is for claim-link holders; the buyer's standing is the order (1207)
        require_claimant(seat, actor)
    return fill_seat(seat, member=member, actor=actor, **values)


def claim_own_seat(order, seat_id, *, member, values=None):
    """The buyer claims their own seat after paying (an event with a form or waiver)."""
    seat = EventOrderSeat.objects.select_related("order").filter(pk=seat_id, order=order, order__buyer=member).first()
    if seat is None:
        from rest_framework.exceptions import NotFound
        raise NotFound()
    from .orders_seating import noting_problem
    with noting_problem(seat, member), prepared_answers(seat.event, member, values or {}):
        return _claim(seat.event, member=member, actor=member, seat_id=seat.pk, values=values or {}, buyer_owned=True)
