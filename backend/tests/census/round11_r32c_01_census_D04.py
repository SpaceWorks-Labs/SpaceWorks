"""Round 32 lane C, shard 01 (decisions 627, 760, 1016): bookings admission, approval, arrival, completion and move cutoffs.

Every proof builds the persisted arrival world (``tests.bookings.arrival_helpers.world``: a tenant, a staff manager, a
scanner grant, an owner member and an instant-approval room) in the New York zone and runs the REAL function with
``timezone.now`` frozen at the scenario's next local midnight (``end``) plus or minus one microsecond.

All rules here are ELAPSED durations from the clock (30-minute arrival lead, lead time minutes, cancellation cutoff hours) except the
advance horizon, which counts the tenant's CALENDAR days (decision 1045); a DST change inside an elapsed span moves nothing; the five
scenarios prove the same instants relative to ``end``.

* ``validate_admission`` / ``create_booking``  start must be ``>= now + lead (60 min)`` and ``<= now + 30 local calendar days``
* ``approve_booking``  a pending booking whose ``ends_at <= now`` cannot be approved
* ``_transition``  ``complete`` needs ``ends_at <= now`` (``require_ended``)
* ``confirm_arrival``  eligible from ``starts - 30 min`` through ``ends`` inclusive
* ``move_locked_booking`` / ``reschedule_booking`` / ``prepare_booking_save``  cancellation cutoff (``now < starts - cutoff``)
  and the new start must be after ``now + cutoff``
* ``services_broadcasts.change``  a draft queues only while ``window_end > now`` and fewer than 10 were queued within the hour
"""
from datetime import UTC, timedelta
from zoneinfo import ZoneInfo
from uuid import uuid4

from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.adapters.d04_callables import callable_case
from tests.census.scenarios_census_D04 import EDGE, key

HOUR, DAY = timedelta(hours=1), timedelta(days=1)
CUTOFF = 24


def local_horizon(now, days):
    """``now`` plus N CALENDAR days in New York, keeping the wall time (decision 1045); an independent zoneinfo oracle."""
    return (now.astimezone(ZoneInfo("America/New_York")).replace(tzinfo=None) + days * DAY).replace(tzinfo=ZoneInfo("America/New_York")).astimezone(UTC)


def arrival_world(patch, end, *, away=False):
    """The arrival world, a New York tenant, a 24 h cutoff and the confirmed booking stamped to ``[end-1h, end]``."""
    from apps.bookings.models import BookableSpace, Booking
    from apps.makerspaces.models import Makerspace
    from tests.bookings.arrival_helpers import world
    w = world("r32c-" + uuid4().hex[:10])
    Makerspace.objects.filter(pk=w.tenant.pk).update(timezone="America/New_York")
    BookableSpace.objects.filter(pk=w.resource.pk).update(cancellation_cutoff_hours=CUTOFF)
    stamped = end + 10 * DAY if away else end  # ``away``: park the confirmed booking where it blocks no probe slot
    Booking.objects.filter(pk=w.booking.pk).update(starts_at=stamped - HOUR, ends_at=stamped)
    w.tenant.refresh_from_db()
    w.resource.refresh_from_db()
    w.booking.refresh_from_db()
    return w


def refused(call, *exceptions):
    flat = tuple(item for group in exceptions for item in (group if isinstance(group, tuple) else (group,)))
    try:
        call()
    except flat:
        return True
    return False


def pending_clone(w, starts, ends):
    from apps.bookings.models import Booking
    return Booking.objects.create(space=w.resource, member=w.owner, name=w.booking.name, email=w.booking.email,
                                  phone=w.booking.phone, starts_at=starts, ends_at=ends, status="pending")


def _errors():
    from django.core.exceptions import ValidationError as DjangoValidationError
    from rest_framework import serializers
    from apps.bookings.exceptions import BookingInvalidTransition
    return (serializers.ValidationError, DjangoValidationError), BookingInvalidTransition


def admission(invoke, case, patch):
    from apps.bookings.models import Booking
    invalid, _ = _errors()
    w = arrival_world(patch, case.bounds[1], away=True)
    now = case.bounds[1]
    freeze(patch, now)
    far = local_horizon(now, 30)
    for starts, ok in ((now + HOUR, True), (now + HOUR - EDGE, False), (far, True), (far + EDGE, False)):
        row = Booking(space=w.resource, name="Ada", email="ada@example.test", phone="1", starts_at=starts,
                      ends_at=starts + HOUR, status="pending")
        got = not refused(lambda: invoke(w.resource, row, now=now, actor=w.manager), invalid)
        assert got is ok, (case.name, starts, ok)


def creation(invoke, case, patch):
    from apps.bookings.models import Booking
    invalid, _ = _errors()
    w = arrival_world(patch, case.bounds[1], away=True)
    now = case.bounds[1]
    freeze(patch, now)
    far = local_horizon(now, 30)
    for starts, ok in ((now + HOUR, True), (now + HOUR - EDGE, False), (far, True), (far + EDGE, False)):
        before = Booking.objects.filter(space=w.resource).count()
        got = not refused(lambda: invoke(w.resource, member=w.owner, actor=w.owner, starts_at=starts, ends_at=starts + HOUR), invalid)
        assert got is ok, (case.name, starts, ok)
        assert Booking.objects.filter(space=w.resource).count() == before + (1 if ok else 0), (case.name, starts)


def approval(invoke, case, patch):
    from apps.bookings.models import Booking
    _, invalid = _errors()
    w = arrival_world(patch, case.bounds[1], away=True)
    now = case.bounds[1]
    freeze(patch, now)
    for ends, ok in ((now, False), (now + EDGE, True)):
        row = pending_clone(w, ends - HOUR, ends)
        got = not refused(lambda: invoke(row, actor=w.manager), invalid)
        assert got is ok, (case.name, ends, ok)
        assert (Booking.objects.get(pk=row.pk).status == "confirmed") is ok, (case.name, ends)


def transition(invoke, case, patch):
    _, invalid = _errors()
    w = arrival_world(patch, case.bounds[1])
    end = case.bounds[1]
    for at, ok in ((end - EDGE, False), (end, True)):
        freeze(patch, at)
        w.booking.refresh_from_db()
        got = not refused(lambda: invoke(w.booking, w.manager, "completed", "booking.completed", "completed", require_ended=True), invalid)
        assert got is ok, (case.name, at, ok)
        w.booking.refresh_from_db()
        assert (w.booking.status == "completed") is ok, (case.name, at)


def arrival(invoke, case, patch):
    from apps.bookings.models import BookingCheckInEvent
    _, invalid = _errors()
    w = arrival_world(patch, case.bounds[1])
    start, end = end_minus(case), case.bounds[1]
    lead = start - timedelta(minutes=30)
    for at, ok in ((lead - EDGE, False), (lead, True), (end, True), (end + EDGE, False)):
        freeze(patch, at)
        got = not refused(lambda: invoke(w.resource, w.credential, actor=w.scanner), invalid)
        assert got is ok, (case.name, at, ok)
    assert BookingCheckInEvent.objects.filter(booking=w.booking, action="arrived").count() == 1, case.name
    w.booking.refresh_from_db()
    assert w.booking.arrived_at == lead, (case.name, w.booking.arrived_at)


def end_minus(case):
    return case.bounds[1] - HOUR


def moves(invoke, case, patch):
    """``move_locked_booking``: refused once ``now >= starts - 24 h`` and for a new start at or before ``now + 24 h``."""
    from apps.bookings.models import Booking
    invalid, transition_invalid = _errors()
    w = arrival_world(patch, case.bounds[1])
    start = end_minus(case)
    cutoff = start - timedelta(hours=CUTOFF)
    freeze(patch, cutoff)
    row = Booking.objects.get(pk=w.booking.pk)
    new = cutoff + timedelta(hours=CUTOFF) + DAY  # a far enough new start
    assert refused(lambda: invoke(w.resource, row, actor=w.owner, starts_at=new, ends_at=new + HOUR, now=cutoff), transition_invalid), case.name
    early = cutoff - EDGE
    freeze(patch, early)
    row = Booking.objects.get(pk=w.booking.pk)
    near = early + timedelta(hours=CUTOFF)  # exactly at the new-time cutoff: refused
    assert refused(lambda: invoke(w.resource, row, actor=w.owner, starts_at=near, ends_at=near + HOUR, now=early), invalid, transition_invalid), case.name
    row = Booking.objects.get(pk=w.booking.pk)
    far = near + EDGE + HOUR  # past the lead time and after the cutoff
    moved = invoke(w.resource, row, actor=w.owner, starts_at=far, ends_at=far + HOUR, now=early)
    assert Booking.objects.get(pk=moved.pk).starts_at == far, case.name


def reschedule(invoke, case, patch):
    from apps.bookings.models import Booking
    _, invalid = _errors()
    w = arrival_world(patch, case.bounds[1])
    cutoff = end_minus(case) - timedelta(hours=CUTOFF)
    new = cutoff + timedelta(hours=CUTOFF) + DAY + HOUR
    freeze(patch, cutoff)
    assert refused(lambda: invoke(w.booking, actor=w.owner, starts_at=new, ends_at=new + HOUR), invalid), case.name
    freeze(patch, cutoff - EDGE)
    moved = invoke(Booking.objects.get(pk=w.booking.pk), actor=w.owner, starts_at=new, ends_at=new + HOUR)
    assert Booking.objects.get(pk=moved.pk).starts_at == new, case.name


def save_policy(invoke, case, patch):
    from apps.bookings.models import Booking
    _, invalid = _errors()
    w = arrival_world(patch, case.bounds[1])
    cutoff = end_minus(case) - timedelta(hours=CUTOFF)
    for at, new_start, ok in ((cutoff, cutoff + 3 * DAY, False), (cutoff - EDGE, cutoff - EDGE + timedelta(hours=CUTOFF), False),
                              (cutoff - EDGE, cutoff - EDGE + timedelta(hours=CUTOFF) + EDGE, True)):
        freeze(patch, at)
        row = Booking.objects.select_related("space").get(pk=w.booking.pk)
        row.starts_at, row.ends_at = new_start, new_start + HOUR
        got = not refused(lambda: invoke(row, {}), invalid)
        assert got is ok, (case.name, at, new_start, ok)


def broadcast_world(patch):
    from tests.bookings.bk_d_helpers import fixture
    from apps.makerspaces.models import Makerspace
    tenant, manager, sender, resource, grant, user, booking = fixture(patch, "r32c-" + uuid4().hex[:8])
    Makerspace.objects.filter(pk=tenant.pk).update(timezone="America/New_York")
    return resource, sender


def draft_row(resource, sender, window_end, queued_at=None):
    from apps.bookings.models_broadcasts import BookingBroadcast
    from apps.bookings.services_broadcasts import compose
    from django.utils import timezone
    now = timezone.now()
    row = compose(resource, sender, subject="Hi", body="{{ name }}", window_start=now, window_end=now + DAY)
    changes = {"window_start": window_end - DAY, "window_end": window_end}
    if queued_at is not None:
        changes.update(status="queued", queued_at=queued_at)
    BookingBroadcast.objects.filter(pk=row.pk).update(**changes)
    return BookingBroadcast.objects.get(pk=row.pk)


def broadcast(invoke, case, patch):
    from rest_framework.exceptions import Throttled, ValidationError
    resource, sender = broadcast_world(patch)
    end = case.bounds[1]
    # window: queued only while window_end > now
    for at, ok in ((end - EDGE, True), (end, False)):
        row = draft_row(resource, sender, end)
        freeze(patch, at)
        got = not refused(lambda: invoke(row, sender, "queue"), ValidationError)
        assert got is ok, (case.name, "window", at)
    # hourly throttle: ten queued exactly one hour before count, one microsecond older do not
    older = [draft_row(resource, sender, end + DAY, queued_at=end - HOUR) for _ in range(10)]
    fresh = draft_row(resource, sender, end + DAY)
    freeze(patch, end)
    assert refused(lambda: invoke(fresh, sender, "queue"), Throttled), case.name
    freeze(patch, end + EDGE)
    invoke(fresh, sender, "queue")
    assert len(older) == 10


_A, _B, _T, _S, _R, _P, _E, _G = (key("bookings.admission", "validate_admission"), key("bookings.services_bookings", "create_booking"),
    key("bookings.services_bookings", "approve_booking"), key("bookings.services_transitions", "_transition"),
    key("bookings.services_arrival", "confirm_arrival"), key("bookings.services_staff_edit", "move_locked_booking"),
    key("bookings.services_reschedule", "reschedule_booking"), key("bookings.services_arrival_policy", "prepare_booking_save"))
_BC = key("bookings.services_broadcasts", "change")
CASES = {
    _A: callable_case(_A, admission), _B: callable_case(_B, creation), _T: callable_case(_T, approval),
    _S: callable_case(_S, transition), _R: callable_case(_R, arrival), _P: callable_case(_P, moves),
    _E: callable_case(_E, reschedule), _G: callable_case(_G, save_policy), _BC: callable_case(_BC, broadcast),
}
DATABASE_CASES = set(CASES)
