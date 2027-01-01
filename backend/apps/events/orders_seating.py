"""A paid place that could not be filled yet (decision 2265).

The buyer has paid, so a refusal while their place becomes a registration is never only a
log line: the reason stays on the seat as a code, the buyer reads it in My orders and the
desk in the event's orders, and the order sweep tries again until the event ends. A place
sold before 1.0.0 has never been examined (`seating_checked_at` is null), so the same sweep
seats the people who paid and got nothing, confirms a paid registration that was left waiting,
and says so where the event is over. Trying again is safe: `fill_seat` locks the seat and
refuses one that is already claimed.
"""

import logging
from contextlib import contextmanager
from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError

from apps.audit.services import record

from .exceptions import DuplicateRegistration, EventInvalidTransition, RegistrationClosed, RegistrationRejected
from .models import Event, EventOrder, EventOrderSeat, EventRegistration
from .services_write_boundary import event_write

logger = logging.getLogger(__name__)
RETRY_AFTER = timedelta(minutes=15)
PROBLEMS = (
    ("answers_needed", "The event's questions or waiver are still open"),
    ("already_registered", "The person already has a place"),
    ("contact_taken", "Another entry of this event uses the same email address"),
    ("email_missing", "The account has no email address"),
    ("not_allowed", "This event does not admit the account"),
    ("refunded", "Money for the order was given back"),
    ("closed", "The event is over or not published"),
    ("try_again", "It did not work this time"),
)
#: The link itself was wrong, so nothing is known about the place.
_NOT_ABOUT_THE_PLACE = {"claim_invalid", "claim_email_mismatch",
                        # The space is frozen: nothing may be written into it, a note included.
                        "space_read_only", "space_suspended", "tenant_migration_quiesced",
                        "tenant_migration_gate_unavailable"}
#: Nothing more happens by itself to a place of an event that is over.
_FINAL = ("closed", "refunded")
_WAITING = (EventRegistration.Status.WAITLISTED, EventRegistration.Status.PENDING_APPROVAL)
_FORM_CODES = {"operation_required", "form_preparation_required", "invalid_form_input", "host_waiver_required"}


def _refusal_code(exc):
    detail = getattr(exc, "detail", None)
    code = detail.get("code") if isinstance(detail, dict) else None
    if isinstance(code, list):
        code = code[0] if code else None
    return str(code or getattr(exc, "code", "") or getattr(exc, "default_code", ""))


def problem_code(exc, seat, member):
    """The reason to show for `exc`, or "" when it says nothing about the place."""
    code, detail = _refusal_code(exc), getattr(exc, "detail", None)
    if code in _NOT_ABOUT_THE_PLACE:
        return ""
    if code == "place_refunded":
        return "refunded"
    if isinstance(exc, DuplicateRegistration) or code == "already_registered":
        return "already_registered"
    if isinstance(exc, (EventInvalidTransition, RegistrationClosed)):
        return "closed"
    if isinstance(exc, RegistrationRejected):
        return "not_allowed"
    if code in _FORM_CODES:
        return "answers_needed"
    if isinstance(exc, ValidationError):
        if isinstance(detail, dict) and "email" in detail:
            return "contact_taken" if (member.email or "").strip() else "email_missing"
        return "answers_needed" if seat.event.custom_form else "try_again"
    if isinstance(exc, APIException) and exc.status_code == 403:
        return "not_allowed"
    return "try_again"


def mark(seat, problem, *, actor, buyers=False):
    """Keep why the place is empty. The audit trail gets one entry per change of reason, not one per retry.

    `buyers` also remembers that the place was tried for the buyer: only such a place is tried again.
    """
    changed, seat.seating_problem, seat.seating_checked_at = seat.seating_problem != problem, problem, timezone.now()
    seat.buyer_seat = seat.buyer_seat or buyers
    seat.save(update_fields=["seating_problem", "seating_checked_at", "buyer_seat"])
    if changed and problem:
        record(actor, "event.seat_not_filled", makerspace=seat.makerspace, target=seat.order,
               meta={"order_id": seat.order_id, "seat_id": seat.pk, "reason": problem})


def fill_buyer_seat(seat, *, actor):
    """Put the buyer on their own place; returns "" or why it did not work (caller holds the boundary)."""
    from .orders_claims import fill_seat
    try:
        with transaction.atomic():
            fill_seat(seat, member=seat.order.buyer, actor=actor)
        return ""
    except Exception as exc:
        problem = problem_code(exc, seat, seat.order.buyer) or "try_again"
        logger.log(logging.WARNING if problem == "try_again" else logging.INFO, "event_order_seat_not_filled",
                   extra={"seat_id": seat.pk, "reason": problem, "failure_type": type(exc).__name__})
    mark(seat, problem, actor=actor, buyers=True)
    return problem


@contextmanager
def noting_problem(seat, member):
    """A refused claim still reaches the claimant, and its reason is kept for the buyer and the desk."""
    try:
        yield
    except Exception as exc:
        problem = problem_code(exc, seat, member)
        if problem:
            try:
                _note(seat.event, actor=member, seat_id=seat.pk, problem=problem)
            except Exception as error:
                logger.warning("event_order_seat_note_failed", extra={"seat_id": seat.pk,
                                                                      "failure_type": type(error).__name__})
        raise


def _open_seat(event, seat_id):
    seat = (EventOrderSeat.objects.select_for_update(of=("self",))
            .select_related("order__buyer", "line__ticket_type", "event", "makerspace")
            .filter(pk=seat_id, event=event).first())
    if seat is None or seat.status != EventOrderSeat.Status.UNCLAIMED or seat.order.status != EventOrder.Status.PAID:
        return None
    return seat


@event_write
def _note(event, *, actor, seat_id, problem):
    seat = _open_seat(event, seat_id)
    if seat is not None:
        mark(seat, problem, actor=actor)


def due_seats(limit):
    from apps.makerspaces.scheduled_scope import live_space_ids
    from .tasks_sweeps import take_ids
    now = timezone.now()
    # Someone who already has a place names another person for this one; trying again cannot help.
    again = Q(buyer_seat=True, seating_checked_at__lte=now - RETRY_AFTER) & ~Q(
        seating_problem__in=("", "already_registered"))
    unseen = Q(seating_checked_at__isnull=True)
    coming = Q(event__status=Event.Status.PUBLISHED, event__ends_at__gt=now)
    empty = Q(status=EventOrderSeat.Status.UNCLAIMED)
    # Paid, but approval, a smaller event or a full one left the registration waiting before 1.0.0.
    waiting = Q(status=EventOrderSeat.Status.CLAIMED, registration__status__in=_WAITING) & (
        unseen | Q(seating_checked_at__lte=now - RETRY_AFTER))
    over = empty & ~coming & (unseen | Q(buyer_seat=True) & ~Q(seating_problem__in=_FINAL))
    return take_ids("order-seats", EventOrderSeat.objects.filter(
        coming & (empty & (unseen | again) | waiting) | over, order__status=EventOrder.Status.PAID,
        makerspace_id__in=live_space_ids("events")), limit=limit)


def retry_seat(seat_id):
    from apps.accounts.models import User
    # Ids only: the seat's address is private until the boundary admits the read.
    ids = EventOrderSeat.objects.filter(pk=seat_id).values_list("event_id", "order__buyer_id", "status").first()
    if ids is None:
        return False
    event = Event.objects.get(pk=ids[0])
    if ids[2] == EventOrderSeat.Status.CLAIMED:
        return _confirm_waiting(event, actor=None, seat_id=seat_id)
    if event.status != Event.Status.PUBLISHED or event.ends_at <= timezone.now():
        return _keep_reason(event, actor=None, seat_id=seat_id, problem="closed")
    buyer = User.objects.get(pk=ids[1])
    try:
        return _retry(event, member=buyer, actor=buyer, seat_id=seat_id)
    except Exception as exc:  # refused before the place was reached, for example an account that is switched off
        logger.warning("event_order_seat_retry_refused", extra={"seat_id": seat_id, "failure_type": type(exc).__name__})
        problem = "not_allowed" if isinstance(exc, PermissionDenied) else "try_again"
    return _keep_reason(event, actor=None, seat_id=seat_id, problem=problem)


@event_write
def _keep_reason(event, *, actor, seat_id, problem):
    """Say on the buyer's own place why it stays empty, as the system and not as the buyer. Registers nobody."""
    from .orders_attendees import is_buyer_seat
    from .orders_money_back import money_back
    seat = _open_seat(event, seat_id)
    if seat is None:
        return False
    if is_buyer_seat(seat):
        mark(seat, "refunded" if money_back(seat, partly=True) else problem, actor=actor, buyers=True)
    else:
        mark(seat, seat.seating_problem, actor=actor)
    return False


@event_write
def _confirm_waiting(event, *, actor, seat_id):
    """A paid place whose registration still waits for approval or room: confirm it, or keep why not."""
    from .orders_context import filling_seat
    from .orders_money_back import money_back
    from .registration_locks import _lock_registration
    from .services_registration_state import _promote
    seat = (EventOrderSeat.objects.select_for_update(of=("self",)).select_related("order", "event", "makerspace", "registration")
            .filter(pk=seat_id, event=event, status=EventOrderSeat.Status.CLAIMED, order__status=EventOrder.Status.PAID,
                    registration__status__in=_WAITING).first())
    if seat is None:
        return False
    problem = "refunded" if money_back(seat, partly=True) else ""
    if not problem:
        try:
            with transaction.atomic(), filling_seat(seat):
                registration = _lock_registration(event, seat.registration_id)
                _promote(event, actor, [registration], 1, mode="paid_place")
        except Exception as exc:
            problem = problem_code(exc, seat, seat.registration) or "try_again"
            logger.warning("event_order_place_not_confirmed", extra={"seat_id": seat.pk, "reason": problem,
                                                                    "failure_type": type(exc).__name__})
    mark(seat, problem, actor=actor)
    return not problem


@event_write
def _retry(event, *, member, actor, seat_id):
    from .orders_attendees import is_buyer_seat
    from .orders_money_back import money_back
    seat = _open_seat(event, seat_id)
    if seat is None:
        return False
    if not is_buyer_seat(seat):  # someone else's place waits for them to claim it
        mark(seat, seat.seating_problem, actor=actor)
        return False
    if money_back(seat, partly=True):  # a person may still take it after a part refund; the sweep never does
        mark(seat, "refunded", actor=actor, buyers=True)
        return False
    return not fill_buyer_seat(seat, actor=actor)
