"""Venue fees for hosting (release 2 L6, #128 C-20, Q-V1 (a)): configure, preview, charge.

Staff with event management set who pays (a person's account -- a member running their
own event, or a co-hosting organisation's contact), an optional room and Free / Custom /
Inherit. The amount always comes from `pricing.quote("events", event, params=
{"venue_fee": row})`, never computed here. The fee is charged ONCE: when the event is
published (confirmed), or earlier by an explicit staff "Charge now". It is one `Payment`
(subject `event_venue_fee`, events income) through the record-first ledger seam; a quote
of 0 raises nothing and is audited. After charging the row is frozen: staff waive or
refund it only through the existing payment decisions (#59).
"""

from django.utils.translation import gettext

from django.db import transaction
from django.http import Http404
from django.utils import timezone

from apps.audit.services import record

from .feature_gates import require_feature
from .models import EventVenueFee
from .models_booking_decision import EventBookingDecision
from .orders_errors import OrderRefused
from apps.bookings.constants import LIVE_BOOKING_STATUSES

FIELDS = ("payer", "organization", "room", "mode", "basis", "amount")


def payer_has_standing(event, payer):
    from apps.accounts.staff_identity import is_person
    from apps.accounts.tenant_refusal import has_standing
    from apps.organizations.models import OrganizationMembership

    if not payer.is_active or not is_person(payer):
        return False
    return (
        has_standing(payer, event.makerspace_id)
        or event.created_by_id == payer.pk
        or event.registrations.filter(member=payer).exclude(status__in=("cancelled", "rejected")).exists()
        or OrganizationMembership.objects.filter(
            user=payer, status=OrganizationMembership.Status.ACTIVE, organization__is_active=True,
            organization__review_status="approved",
            organization__makerspace_links__makerspace_id=event.makerspace_id,
        ).exists()
    )


def _require_billing_parties(event, payer, organization):
    if not payer_has_standing(event, payer) or (
        organization is not None and not organization.makerspace_links.filter(makerspace_id=event.makerspace_id).exists()
    ):
        raise Http404


def refuse_room_already_booked(event, room):
    """Open items B9: a live, charged booking of the same room over the event window would bill
    the room twice (that booking's own charge plus this fee). Link the booking to the event instead,
    or leave the room off the fee. House bookings carry no charge and do not count."""
    from apps.bookings.models import Booking
    if room is None:
        return
    clash = Booking.objects.filter(
        space=room, is_house=False, status__in=LIVE_BOOKING_STATUSES,
        starts_at__lt=event.ends_at, ends_at__gt=event.starts_at,
    ).order_by("starts_at", "id").values_list("pk", flat=True).first()
    if clash is not None:
        raise OrderRefused("venue_room_already_booked",
                           gettext("A booking already holds this room during the event. Link that booking to the "
                           "event, or remove the room from the venue fee, so the room is not charged twice."))


def venue_quote(event, fee):
    from apps.payments.pricing import quote
    return quote(event.makerspace, "events", event, params={"venue_fee": fee}, discounts=False)


@transaction.atomic
def configure(event, *, actor, **values):
    from apps.accounts.account_kind_guards import require_member_account
    from .services import _locked_event
    event = _locked_event(event.pk)
    require_feature(event, "events.venue_fees")
    fee = EventVenueFee.objects.select_for_update().filter(event=event).first()
    if fee is not None:
        values = {**{key: getattr(fee, key) for key in FIELDS}, **values}  # what is left out keeps its value
    _require_billing_parties(event, values["payer"], values.get("organization"))
    require_member_account(values["payer"])
    if EventBookingDecision.objects.filter(event_id=event.pk).exists():
        raise OrderRefused("venue_owned_by_booking", gettext("The booking owns this venue charge."))
    if fee is not None and fee.status == EventVenueFee.Status.CHARGED:
        raise OrderRefused("venue_fee_charged", gettext("The venue fee was already charged; settle or waive that charge."))
    room = values.get("room")
    if room is not None and room.makerspace_id != event.makerspace_id:
        raise OrderRefused("venue_fee_charged", gettext("Choose a room of this space."))
    refuse_room_already_booked(event, room)
    fee = fee or EventVenueFee(makerspace=event.makerspace, event=event)
    for key in FIELDS:
        if key in values:
            setattr(fee, key, values[key])
    if fee.mode != EventVenueFee.Mode.CUSTOM:
        fee.amount = None
    fee.status, fee.updated_by = EventVenueFee.Status.CONFIGURED, actor
    fee.charge_attempts, fee.last_charge_error, fee.charge_retry_blocked = 0, "", False
    fee.full_clean(exclude=("makerspace", "event"))
    fee.save()
    record(actor, "event.venue_fee_configured", makerspace=event.makerspace, target=fee,
           meta={"event_id": event.pk, "mode": fee.mode, "basis": fee.basis, "room_id": fee.room_id,
                 "payer_id": fee.payer_id, "organization_id": fee.organization_id})
    return fee


@transaction.atomic
def charge(event, *, actor):
    """Raise the venue-fee charge now. Returns `(fee, payment_or_None)`."""
    from apps.payments.availability import charge_tracking_enabled
    from apps.payments.models import Payment
    from apps.payments.pricing.charging import raise_priced
    from .services import _locked_event
    event = _locked_event(event.pk)
    if EventBookingDecision.objects.filter(event_id=event.pk).exists():
        raise OrderRefused("venue_owned_by_booking", gettext("The booking owns this venue charge."))
    require_feature(event, "events.venue_fees")
    if event.status == "cancelled":  # EVT-GAP-B: a cancelled event never bills its host (the retry job would charge it later)
        raise OrderRefused("venue_fee_event_cancelled", gettext("This event was cancelled, so its venue fee is not charged."))
    fee = EventVenueFee.objects.select_for_update().filter(event=event).first()
    if fee is None or fee.status != EventVenueFee.Status.CONFIGURED:
        raise OrderRefused("venue_fee_charged", gettext("There is no venue fee waiting to be charged."))
    _require_billing_parties(event, fee.payer, fee.organization)
    refuse_room_already_booked(event, fee.room)
    fee.charge_attempts += 1
    fee.last_charge_error, fee.charge_retry_blocked = "", False
    fields = ["status", "charged_at", "charge_attempts", "last_charge_error", "charge_retry_blocked", "updated_at"]
    if not charge_tracking_enabled(event.makerspace, "events"):
        # #184 G6: event charges are off, so hosting is free -- the fee resolves FREE, not stuck.
        fee.status, fee.charged_at = EventVenueFee.Status.FREE, timezone.now()
        fee.save(update_fields=fields)
        record(actor, "event.venue_fee_charged", makerspace=event.makerspace, target=fee,
               meta={"event_id": event.pk, "payment_id": None, "total": "0", "charges_off": True})
        return fee, None
    priced = venue_quote(event, fee)
    payment = raise_priced(priced, makerspace=event.makerspace, subject_type=Payment.SubjectType.EVENT_VENUE_FEE,
                           subject_id=fee.pk, member=fee.payer, created_by=actor or fee.payer, target=fee,
                           subject_label=f"Venue fee - {event.title}"[:255], due_at=event.starts_at)
    fee.status = EventVenueFee.Status.CHARGED if payment is not None else EventVenueFee.Status.FREE
    fee.charged_at = timezone.now()
    fee.save(update_fields=fields)
    record(actor, "event.venue_fee_charged", makerspace=event.makerspace, target=fee,
           meta={"event_id": event.pk, "payment_id": getattr(payment, "pk", None), "total": str(priced.total)})
    return fee, payment


def on_event_published(event, actor):
    """Lane L6 hook from `services_lifecycle.publish`: the event is confirmed, charge its fee."""
    from apps.makerspaces.platform import feature_enabled
    if not feature_enabled(event.makerspace, "events.venue_fees"):
        return
    fee = EventVenueFee.objects.filter(event=event, status=EventVenueFee.Status.CONFIGURED).first()
    if fee is None:
        return
    from .venue_fee_retry import attempt_charge

    transaction.on_commit(lambda: attempt_charge(fee, actor=actor), robust=True)
