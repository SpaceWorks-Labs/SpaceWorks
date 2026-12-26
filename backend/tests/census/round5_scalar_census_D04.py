"""Time witnesses for previously xfailed gaps (decisions 573/575/576/581).

The code contracts are login_codes' inclusive expiry, services_schedule's
occupied window and strict cancellation cutoff, cancellation_policy's event
cutoff, and run_window's documented whole-second authorization interval.
Only clocks are injected; policy helpers and authority checks are not patched.
"""
from datetime import timedelta
from types import SimpleNamespace as NS

from django.test import override_settings

from tests.census.adapters.d04_boundaries import edge_probes
from tests.census.adapters.d04_points import Probe, point_adapter
from tests.census.scenarios_census_D04 import EDGE, key


def login_expiry(case, patch):
    from apps.accounts import login_codes

    end = case.bounds[1]
    outcomes = (Probe(expected=False), Probe(expected=True), Probe(expected=True))
    yield from edge_probes(end, outcomes, lambda at: {"expiry": end, "now": at})

    def bind(at):
        patch.setattr(login_codes.timezone, "now", lambda: at)
        return {"expiry": end}

    yield from edge_probes(end, outcomes, bind)
    yield Probe({"expiry": None, "now": case.now}, True)
    yield Probe({"expiry": None}, True)


def login_ttl(case, patch):
    from apps.accounts import login_codes

    patch.setattr(login_codes.timezone, "now", lambda: case.now)
    for seconds in (0, 1, 600):
        end = case.now + timedelta(seconds=seconds)
        yield Probe({"now": case.now, "ttl_seconds": seconds}, end)
        yield Probe({"ttl_seconds": seconds}, end)
    with override_settings(LOGIN_CODE_TTL_SECONDS=600):
        yield Probe({}, case.now + timedelta(seconds=600))
        yield Probe({"now": case.now}, case.now + timedelta(seconds=600))


def booking_window(case, patch):
    start, end = case.bounds
    for before, after in ((0, 0), (15, 30)):
        space = NS(buffer_before_minutes=before, buffer_after_minutes=after, makerspace=case.space())
        yield Probe({"space": space, "starts_at": start, "ends_at": end},
                    (start - timedelta(minutes=before), end + timedelta(minutes=after)))


def booking_cutoff(case, patch):
    for hours in (0, 2):
        booking = NS(starts_at=case.bounds[1], space=NS(cancellation_cutoff_hours=hours))
        yield Probe({"booking": booking}, case.bounds[1] - timedelta(hours=hours))


def booking_cancel(case, patch):
    from apps.bookings.models import Booking

    booking = NS(starts_at=case.bounds[1], space=NS(cancellation_cutoff_hours=2))
    cutoff = case.bounds[1] - timedelta(hours=2)
    before_by_status = {"pending": True, "confirmed": True, "rejected": False,
                        "cancelled": False, "completed": False, "no_show": False}
    assert set(Booking.Status.values) == set(before_by_status)
    for status, allowed in before_by_status.items():
        booking.status = status
        yield from edge_probes(cutoff, (Probe(expected=allowed), Probe(expected=False), Probe(expected=False)),
                               lambda at: {"booking": booking, "now": at})


def event_cutoff(case, patch):
    for hours in (None, 0, 2):
        event = NS(starts_at=case.bounds[1], cancellation_cutoff_hours=hours, makerspace=case.space())
        yield Probe({"event": event}, case.bounds[1] - timedelta(hours=hours or 0))


def event_cancel(case, patch):
    from apps.events import cancellation_policy
    from apps.events.models import Event, EventRegistration

    event = NS(starts_at=case.bounds[1], cancellation_cutoff_hours=2, makerspace=case.space())
    registration = NS(event=event)
    cutoff = case.bounds[1] - timedelta(hours=2)
    event_statuses = ("published", "draft", "completed", "cancelled")
    registration_statuses = ("pending_approval", "registered", "waitlisted", "attended", "rejected", "cancelled")
    assert set(Event.Status.values) == set(event_statuses)
    assert set(EventRegistration.Status.values) == set(registration_statuses)
    for event_status in event_statuses:
        event.status = event_status
        for status in registration_statuses:
            registration.status = status
            allowed = event_status == "published" and status in ("pending_approval", "registered", "waitlisted")
            outcomes = (Probe(expected=allowed), Probe(expected=False), Probe(expected=False))
            yield from edge_probes(cutoff, outcomes, lambda at: {"registration": registration, "now": at})

            def bind(at):
                patch.setattr(cancellation_policy.timezone, "now", lambda: at)
                return {"registration": registration}

            yield from edge_probes(cutoff, outcomes, bind)


def detection_window(case, patch):
    start, end = case.bounds
    request = NS(started_at=None, completed_at=None, failed_at=None, cancelled_at=None)
    yield Probe({"request": request}, None)
    request.started_at = start
    yield Probe({"request": request}, (start, None))
    # c04766918: only whole seconds inside the run; a shared boundary second belongs to neither run.
    second = timedelta(seconds=1)
    request.started_at = start + EDGE
    yield Probe({"request": request}, (start + second, None))
    for field in ("completed_at", "failed_at", "cancelled_at"):
        setattr(request, field, end + EDGE)
        yield Probe({"request": request}, (start + second, end))
        setattr(request, field, None)
    request.completed_at, request.failed_at, request.cancelled_at = end, end - EDGE, end + EDGE
    # The earliest terminal timestamp wins; its own partial second is left out.
    yield Probe({"request": request}, (start + second, end - second))


CASES = {operation: point_adapter(operation, witnesses) for operation, witnesses in (
    (key("accounts.login_codes", "is_expired"), login_expiry),
    (key("accounts.login_codes", "expires_at"), login_ttl),
    (key("bookings.services_schedule", "occupied_window"), booking_window),
    (key("bookings.services_schedule", "cancellation_cutoff"), booking_cutoff),
    (key("bookings.services_schedule", "member_can_cancel"), booking_cancel),
    (key("events.cancellation_policy", "cancellation_cutoff"), event_cutoff),
    (key("events.cancellation_policy", "member_can_cancel"), event_cancel),
    (key("devices.services_adapter_detect", "run_window"), detection_window),
)}
