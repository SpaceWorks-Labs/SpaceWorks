"""Round 11 lane ``op`` (decision 760): shared persisted world builders and independent oracles.

The ``round11_op_NN_census_D04.py`` shards register rows; this module owns what they share, so each domain's
world is built once: operations/inventory report worlds (bookings, events), payments/charges worlds
(billing settings, pending charges, pay links) and presence sessions. The oracles are independent of the
product: a tenant's local midnight is derived with ``zoneinfo`` (never ``local_day_bounds``), and the
bucket label of a day is spelled out here.
"""
from datetime import date, datetime, timedelta, timezone as dt_timezone
from decimal import Decimal
from itertools import count
from zoneinfo import ZoneInfo

from django.utils import timezone

NY = ZoneInfo("America/New_York")
ONE_DAY = timedelta(days=1)
HOUR = timedelta(hours=1)
_SUBJECTS = count(9000)
CASES = {}  # the loader skips an empty group; this module registers nothing itself
DATABASE_CASES = set()


def local_midnight(day):
    """The UTC instant of New York's midnight that opens ``day`` (independent of ``local_day_bounds``)."""
    return datetime(day.year, day.month, day.day, tzinfo=NY).astimezone(dt_timezone.utc)


def local_noon(day):
    return datetime(day.year, day.month, day.day, 12, tzinfo=NY).astimezone(dt_timezone.utc)


def label(day, grain):
    """The calendar label a report groups ``day`` under: ISO week = Monday, month = the 1st."""
    if grain == "week":
        return day - timedelta(days=day.weekday())
    return day.replace(day=1) if grain == "month" else day


def next_boundary(day, grain):
    """The first local day of the NEXT period after the one containing ``day``."""
    if grain == "week":
        return label(day, "week") + timedelta(days=7)
    if grain == "month":
        return (day.replace(day=28) + timedelta(days=4)).replace(day=1)
    return day + ONE_DAY


def probe_instants(case):
    """(instant, the New York calendar day it falls on) around the scenario day, one microsecond either side."""
    start, end = case.bounds
    edge = timedelta(microseconds=1)
    return ((start - edge, case.date - ONE_DAY), (start, case.date), (end - edge, case.date),
            (end, case.date + ONE_DAY))


def freeze_clock(patch, at):
    """Freeze ``timezone.now`` AND ``local_time.local_now`` (which reads ``datetime.now`` directly)."""
    from apps.makerspaces import local_time

    class Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return at.astimezone(tz) if tz else at.replace(tzinfo=None)

    patch.setattr(local_time, "datetime", Frozen)
    patch.setattr(timezone, "now", lambda: at)


# --- operations / inventory report worlds -------------------------------------------------------------
def booking(world, starts_at, ends_at, name="Census room"):
    """A booking on its own bookable space (so no overlap rule couples two rows)."""
    from apps.bookings.models import Booking, BookableSpace

    room = BookableSpace.objects.create(makerspace=world.space, name=name, created_by=world.actor)
    return Booking.objects.create(space=room, member=world.actor, name=world.actor.username,
                                  email=world.actor.email or "census@example.test", phone="1",
                                  starts_at=starts_at, ends_at=ends_at)


def event(world, starts_at, ends_at, title="Census event"):
    from apps.events.models import Event

    return Event.objects.create(makerspace=world.space, title=title, starts_at=starts_at, ends_at=ends_at,
                                is_public=True, status=Event.Status.PUBLISHED)


def registration(row, member):
    from apps.events.models import EventRegistration

    return EventRegistration.objects.create(event=row, member=member, name="Census attendee",
                                            email=member.email or "census@example.test", phone="+919999999999",
                                            status=EventRegistration.Status.REGISTERED)


# --- payments / charges worlds ------------------------------------------------------------------------
def billing_settings(world, **values):
    from apps.payments.models import MakerspaceBillingSettings

    return MakerspaceBillingSettings.objects.update_or_create(makerspace=world.space, defaults=values)[0]


def pending_charge(world, **values):
    """A pending charge raised by staff for someone without an account (``member`` is None unless given)."""
    from apps.payments.models import Payment

    # An event-registration charge must name a registration of THIS space (``validate_subject``), so give each
    # charge its own event and registration; the registrant is not the payer, so ``member`` stays as passed.
    starts = datetime(2030, 1, 1, tzinfo=dt_timezone.utc)
    held = registration(event(world, starts, starts + timedelta(hours=1), title="Census charge " + str(next(_SUBJECTS))),
                        world.actor)
    return Payment.objects.create(
        makerspace=world.space, created_by=world.actor, subject_type=Payment.SubjectType.EVENT_REGISTRATION,
        subject_id=held.pk, amount=Decimal("5.00"), currency="usd", status=Payment.Status.PENDING,
        subject_label="Census charge", **values)


def pay_link(world, payment, token, expires_at, **values):
    from apps.payments.models_pay_links import PaymentPayLink
    from apps.payments.pay_links import digest

    return PaymentPayLink.objects.create(makerspace=world.space, payment=payment, token_digest=digest(token),
                                         expires_at=expires_at, created_by=world.actor, **values)


# --- presence sessions --------------------------------------------------------------------------------
def presence_session(world, started_at, expires_at, **values):
    from apps.presence.models import PresenceSession

    return PresenceSession.objects.create(account=world.actor, member=world.actor, makerspace=world.space,
                                          status="visiting", started_at=started_at, expires_at=expires_at, **values)


def fy_start_for(instant, month):
    """The financial-year start (a date) of the New York day ``instant`` falls on, for a given start month."""
    day = instant.astimezone(NY).date()
    return date(day.year if day.month >= month else day.year - 1, month, 1)
