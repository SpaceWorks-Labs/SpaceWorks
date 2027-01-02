"""Order seats and the people they are held for (release 2 L6, G27).

A placed order holds one seat per admission (`quantity x seats_per_ticket`). The buyer's
own seat names the buyer; the others name an attendee email or nothing yet. Once the
order is paid, every named seat gets a claim invite: a single-use link whose token is
stored only as a SHA-256 digest. The attendee signs in (creating an account if they have
none) with the address the seat names and claims it; only then does the seat become a
registration (`orders_claims`). The buyer can fill in or change a missing email and
chase an attendee who has not claimed yet. Unclaimed seats stay visible to the buyer
and to the organiser.
"""

from django.utils.translation import gettext
import hashlib
import secrets
from datetime import timedelta
from contextlib import contextmanager

from django.conf import settings
from django.db.models import Q
from django.utils import timezone
from django.utils.crypto import salted_hmac

from apps.audit.services import record

from .models import Event, EventOrder, EventOrderLine, EventOrderSeat
from .orders_errors import OrderRefused

CHASE_COOLDOWN = timedelta(hours=24)


def token_digest(token):
    return hashlib.sha256(str(token or "").encode()).hexdigest()


def claim_url(token, space):
    """Names the space, so signing in and every link after claiming lead somewhere."""
    from apps.makerspaces.website_directory import public_url
    return public_url(space, "member", f"ticket-claims/{token}")


def require_seatable(event, buyer):
    """Refuse before any money moves what would leave the buyer's own paid place empty (decision 2265)."""
    from .transfer_recipient import email_taken
    if not (buyer.email or "").strip():
        raise OrderRefused("email_required", gettext("Add an email address to your account before you book your own place."))
    if email_taken(event, buyer):
        raise OrderRefused("already_registered", gettext(
            "Someone is already on the list of this event with your email address. Ask the event team, or buy for others only."),
            event_id=event.pk)


def create_seats(order, *, attendees=(), buyer_attends=True):
    """One unclaimed seat per admission; the buyer's first (member tickets first)."""
    if buyer_attends and order.event.registrations.filter(
            member=order.buyer, status__in=("pending_approval", "registered", "waitlisted", "attended")).exists():
        raise OrderRefused("already_registered", gettext("You already have a place at this event; buy for others only."))
    if buyer_attends:
        require_seatable(order.event, order.buyer)
    lines = sorted(order.lines.filter(kind=EventOrderLine.Kind.TICKET).select_related("ticket_type"),
                   key=lambda line: (line.ticket_type.audience != "member", line.pk))
    emails = list(attendees)
    if buyer_attends:
        emails.insert(0, (order.buyer.email or "").strip().lower())
    buyer_seat = buyer_attends
    for line in lines:
        for _ in range(line.quantity * line.seats_per_unit):
            EventOrderSeat.objects.create(makerspace=order.makerspace, order=order, line=line, event=order.event,
                                          attendee_email=emails.pop(0) if emails else "", buyer_seat=buyer_seat)
            buyer_seat = False
    if any(line.ticket_type.audience == "member" for line in lines) and not buyer_attends:
        raise OrderRefused("order_limit", gettext("A member ticket admits the buyer only."))


def is_buyer_seat(seat):
    if seat.buyer_seat:
        return True  # their address may have changed since the order
    email = (seat.order.buyer.email or "").strip().lower()
    return bool(email) and seat.attendee_email.strip().lower() == email or _sold_as_buyer_seat(seat)


def _sold_as_buyer_seat(seat):
    """An order from before 1.0.0 did not mark the buyer's place, and their address may have changed since.

    Such an order says that the buyer comes too, and their place was made first (every place of a series
    pass is theirs). Once the buyer named somebody for it, it is that person's.
    """
    from apps.audit.models import AuditLog
    order = seat.order
    if order.kind != EventOrder.Kind.PASS and (
            not (order.pricing_snapshot or {}).get("buyer_attends")
            or order.seats.filter(Q(pk__lt=seat.pk) | Q(buyer_seat=True)).exists()):
        return False
    return not AuditLog.objects.filter(makerspace_id=order.makerspace_id, action="event.order_attendees_updated",
                                       meta__order_id=order.pk, meta__seats__contains=[seat.pk]).exists()


def send_invite(seat, *, actor=None, chase=False):
    """Mint a fresh claim token for a named seat and email the link. Never stores the token."""
    from apps.integrations.dispatch import dispatch_email
    if seat.status != EventOrderSeat.Status.UNCLAIMED or not seat.attendee_email:
        return False
    revision = secrets.token_hex(32)
    token = invite_token(seat.pk, revision)
    now = timezone.now()
    seat.claim_token_digest = token_digest(token)
    seat.invited_at = seat.invited_at or now
    if chase:
        seat.reminded_at = now
    seat.save(update_fields=["claim_token_digest", "invited_at", "reminded_at"])
    event, space = seat.event, seat.makerspace
    # Reserve the redacted intent with the seat. Its source rebuilds the same
    # bearer from a non-secret revision and the deployment secret after a pause.
    dispatch_email(makerspace=space, to_email=seat.attendee_email,
        subject=gettext('Your ticket to {title}').format(title=event.title), text_body="",
        stream="events", event="ticket_claim_invite", audience="requester",
        persist_body=False, sync=True, recoverable=True, source_kind="events.ticket_claim",
        source_id=seat.pk, source_metadata={"revision": revision, "digest": seat.claim_token_digest,
                                            "reminder": chase})
    record(actor, "event.seat_invited", makerspace=space, target=seat.order,
           meta={"order_id": seat.order_id, "seat_id": seat.pk, "reminder": chase})
    return True


def invite_token(seat_id, revision, *, secret=None):
    """The stored revision alone cannot authorize a claim; the HMAC key is required."""
    return salted_hmac("events.ticket_claim.v1", f"{seat_id}:{revision}",
                       secret=secret, algorithm="sha256").hexdigest()


def _invite_body(seat, token, chase):
    event, space = seat.event, seat.makerspace
    buyer = seat.order.buyer.display_name or seat.order.buyer.get_full_name() or gettext("Someone")
    body = gettext("{buyer} has a ticket for you to {title} at {space}.\n"
                   "Sign in or create your account with this email address, then claim your place here:\n"
                   "{claim_url}\n").format(buyer=buyer, title=event.title, space=space.name, claim_url=claim_url(token, space))
    return body + (gettext("This is a reminder: the place is still waiting for you.\n") if chase else "")


def prepare_invite(log):
    """Rebuild redacted mail only for its still-current, tenant-owned invitation.

    The seat address and buyer name are private events data, so the rebuild runs
    under the same live read admission as every other events worker (decision 583).
    """
    from django.core.exceptions import ObjectDoesNotExist
    from django.http import Http404
    from rest_framework.exceptions import APIException
    from apps.integrations.delivery_content import render
    from .services_write_boundary import read_boundary
    current = EventOrderSeat.objects.filter(pk=log.source_id, makerspace_id=log.makerspace_id,
        status=EventOrderSeat.Status.UNCLAIMED, order__status=EventOrder.Status.PAID)
    # Only ids are read before admission: loading the seat decrypts its private address and the buyer's name,
    # which a strict scope with no grant refuses (decision 583); the full row loads inside the read admission.
    event_id = current.values_list("event_id", flat=True).first()
    values = log.source_metadata
    if event_id is None or not isinstance(values, dict):
        return False
    revision = values.get("revision")
    if not isinstance(revision, str) or len(revision) != 64:
        return False

    def standing(fresh):
        if not EventOrderSeat.objects.filter(pk=log.source_id, event=fresh, status=EventOrderSeat.Status.UNCLAIMED,
                                             order__status=EventOrder.Status.PAID).exists():
            raise Http404

    try:
        with read_boundary(Event(pk=event_id), actor=None, command="orders_attendees.prepare_invite",
                           revalidate=standing) as event:
            seat = current.select_related("event", "makerspace", "order__buyer").first()
            if seat is None:
                return False
            seat.event = event
            from .orders_money_back import money_back
            # A claim mail may go days late: not for an event that is over or called off, nor a place paid back.
            if (event.status != Event.Status.PUBLISHED or event.ends_at <= timezone.now()
                    or money_back(seat, locked=False)):
                return False
            if seat.claim_token_digest != values.get("digest") or seat.attendee_email != log.to_email:
                return False
            token = next((candidate for secret in [settings.SECRET_KEY, *settings.SECRET_KEY_FALLBACKS]
                if token_digest(candidate := invite_token(seat.pk, revision, secret=secret))
                == seat.claim_token_digest), None)
            if token is None:
                return False
            render(log, subject=gettext('Your ticket to {title}').format(title=event.title),
                   text_body=_invite_body(seat, token, values.get("reminder")))
    except ObjectDoesNotExist:
        return False  # the seat's event is gone: a definite refusal
    except Http404:
        return False
    except APIException as exc:
        # A definite 4xx refusal (standing, module switch) ends this mail for good; a 5xx such as
        # event_pii_unavailable is transient, so it propagates and the outbox retries (decision 583, fail closed not permanent).
        if exc.status_code >= 500:
            raise
        return False
    log._quiet_hours_exempt = True
    return True


def _locked_order(order_id, member):
    order = EventOrder.objects.select_for_update().filter(pk=order_id, buyer=member).first()
    if order is None:
        from rest_framework.exceptions import NotFound
        raise NotFound(gettext("Order not found."))
    return order


@contextmanager
def _buyer_boundary(order, member, *, command):
    from django.shortcuts import get_object_or_404
    from .services_preflight import fresh_actor
    from .services_write_boundary import write_boundary
    from .feature_gates import require_feature

    order = get_object_or_404(EventOrder, pk=order.pk, buyer=member)
    target = order.series if order.series_id else order.event
    event_ids = tuple(order.seats.order_by("event_id").values_list("event_id", flat=True).distinct())
    def revalidate(fresh):
        buyer = fresh_actor(member)
        owned = get_object_or_404(EventOrder, pk=order.pk, buyer=buyer, makerspace_id=fresh.makerspace_id,
                                  event_id=order.event_id, series_id=order.series_id)
        # Every occurrence of a series purchase is part of the same declaration.
        events = list(owned.series.occurrences.all()) if owned.series_id else [owned.event]
        current_ids = set(owned.seats.values_list("event_id", flat=True))
        if current_ids != set(event_ids) or not current_ids <= {event.pk for event in events}:
            from rest_framework.exceptions import NotFound
            raise NotFound()
        from apps.makerspaces.guards import require_module
        require_module(fresh.makerspace, "events")
        require_feature(fresh, "events.orders")
        for event in events:
            require_module(event.makerspace, "events")
            require_feature(event, "events.orders")
    with write_boundary(target, lock_only_tenants=(),
        pii_tenants=(target.makerspace_id,), write_tenants=(target.makerspace_id,),
        actor=member, command=command, revalidate=revalidate,
        additional_event_ids=() if order.series_id else event_ids):
        yield _locked_order(order.pk, member)


def assign_attendees(order, *, member, assignments):
    """The buyer names (or renames) the people for unclaimed seats: `{seat_id: email}`."""
    with _buyer_boundary(order, member, command="orders_attendees.assign_attendees") as order:
        return _assign_attendees(order, member=member, assignments=assignments)


def _assign_attendees(order, *, member, assignments):
    from django.core.validators import validate_email
    if order.status not in (EventOrder.Status.PENDING, EventOrder.Status.PAID):
        raise OrderRefused("order_not_payable", gettext("This order is closed."))
    seats = {seat.pk: seat for seat in order.seats.select_for_update().filter(status=EventOrderSeat.Status.UNCLAIMED)}
    changed = []
    for seat_id, email in assignments.items():
        try:
            seat_key = int(seat_id) if type(seat_id) in (int, str) else None
        except ValueError:
            seat_key = None
        seat = seats.get(seat_key)
        if seat is None:
            raise OrderRefused("claim_invalid", gettext("That seat cannot be changed."), seat_id=seat_id)
        email = (email or "").strip().lower()
        if email:
            validate_email(email)
        previous = seat.attendee_email.strip().lower()
        seat.attendee_email = email
        seat.claim_token_digest = secrets.token_hex(32)  # any earlier link stops working
        seat.invited_at = seat.reminded_at = None
        if email != previous:  # a new person: the old problem was not theirs, and nobody takes the place for them
            seat.buyer_seat, seat.seating_problem, seat.seating_checked_at = False, "", timezone.now()
        seat.save(update_fields=["attendee_email", "claim_token_digest", "invited_at", "reminded_at",
                                 "buyer_seat", "seating_problem", "seating_checked_at"])
        changed.append(seat)
    record(member, "event.order_attendees_updated", makerspace=order.makerspace, target=order,
           meta={"order_id": order.pk, "seats": [seat.pk for seat in changed]})
    if order.status == EventOrder.Status.PAID:
        for seat in changed:
            send_invite(seat, actor=member)
    return order


def chase(order, *, member):
    """Re-send the claim link to every named, unclaimed seat (once a day per seat)."""
    with _buyer_boundary(order, member, command="orders_attendees.chase") as order:
        return _chase(order, member=member)


def _chase(order, *, member):
    if order.status != EventOrder.Status.PAID:
        raise OrderRefused("order_not_payable", gettext("Only a paid order's seats can be claimed."))
    now, sent = timezone.now(), 0
    for seat in order.seats.select_for_update().filter(status=EventOrderSeat.Status.UNCLAIMED).exclude(
            attendee_email=""):
        last = seat.reminded_at or seat.invited_at
        if last and last > now - CHASE_COOLDOWN:
            continue
        sent += bool(send_invite(seat, actor=member, chase=True))
    return sent
