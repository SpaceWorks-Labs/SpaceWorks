"""Round 11 lane ``el``, shape A: instant comparators that read ONLY their arguments (and ``timezone.now``).

One table, one builder (decision 760). Every witness stores the decisive instant at the scenario day's end
(``end``: the next local midnight in New York, a different instant from the UTC midnight in all five scenarios),
runs the REAL function with the clock at ``end - 1us``, ``end`` and ``end + 1us`` and compares with literals taken
from the function's own comparison operator (``<``/``<=``/``>=``): the boundary is a single microsecond, never a day.
Arguments are plain ``SimpleNamespace`` rows because the function reads only attributes; no database is needed.
"""
from datetime import datetime, timedelta
from functools import partial
from types import SimpleNamespace as NS
from zoneinfo import ZoneInfo

from django.utils import timezone

from tests.census.adapters.d04_callables import callable_case
from tests.census.scenarios_census_D04 import EDGE, key

UTC = ZoneInfo("UTC")
NY = ZoneInfo("America/New_York")  # shared with round11_el_03 (do not remove)


def edges(case, which=1):
    point = case.bounds[which]
    return (point - EDGE, point, point + EDGE)


def freeze(patch, at):
    patch.setattr(timezone, "now", lambda: at)


def code_of(call):
    """``ok`` or the ``code`` of the refusal the function raised."""
    from rest_framework.exceptions import APIException

    try:
        call()
    except APIException as error:
        detail = error.detail
        return str(detail["code"]) if isinstance(detail, dict) else str(detail)
    return "ok"


def stamp(moment):
    return f"{moment.astimezone(UTC):%Y-%m-%dT%H:%M:%S}Z"


def check(case, patch, run, expected, *, clock=False, which=1):
    for at, want in zip(edges(case, which), expected, strict=True):
        if clock:
            freeze(patch, at)
        assert run(at) == want, (at, want)


def may_promote(case, invoke, patch):
    from apps.events.models import Event
    end = case.bounds[1]
    check(case, patch, lambda at: invoke(NS(status=Event.Status.PUBLISHED, ends_at=end), at), (True, True, False))
    assert invoke(NS(status=Event.Status.DRAFT, ends_at=end), end) is False


def lease_gate(case, invoke, patch):
    lease = NS(mentor_id=7, lease_uuid="u", generation=2, expires_at=case.bounds[1])
    call = lambda at: code_of(lambda: invoke(lease, mentor_id=7, lease_uuid="u", generation=2, at=at))
    check(case, patch, call, ("ok", "lease_lost", "lease_lost"))
    assert code_of(lambda: invoke(lease, mentor_id=8, lease_uuid="u", generation=2, at=case.now)) == "lease_lost"


def forming_gate(case, invoke, patch):
    end = case.bounds[1]
    config, team = NS(team_lock_at=end), NS(state="forming", roster_reopened_until=None)
    check(case, patch, lambda at: code_of(lambda: invoke(config, team, at=at)), ("ok", "team_locked", "team_locked"))
    reopened = NS(state="forming", roster_reopened_until=end + timedelta(days=1))
    assert code_of(lambda: invoke(config, reopened, at=end + EDGE)) == "ok"  # a reopened roster stays open to its own instant
    assert code_of(lambda: invoke(config, NS(state="locked", roster_reopened_until=None), at=end - EDGE)) == "team_locked"


def judge_phases(case, invoke, patch):
    from apps.events.submissions.stage_judge_reminders import CLOSING, MIDPOINT, OPENED
    end = case.bounds[1]
    round_ = NS(opens_at=end - timedelta(days=1), closes_at=end + timedelta(days=1))  # midpoint == closing - 24h == end
    check(case, patch, lambda at: invoke(round_, at), ([OPENED], [OPENED, MIDPOINT, CLOSING], [OPENED, MIDPOINT, CLOSING]))
    assert invoke(NS(opens_at=None, closes_at=None), end) == [OPENED]


def retention_states(case, invoke, patch, *, live_state):
    end = case.bounds[1]
    live = NS(expired_at=None, state=live_state, expires_at=end)
    final = "retention_finalization_required"
    check(case, patch, lambda at: invoke(live, now=at), ("required", final, final))
    gone = NS(expired_at=end, state="expired", expires_at=end)
    assert invoke(gone, now=end + EDGE) == "expected_expired"


def listed_gate(case, invoke, patch):
    from apps.events.models import Event
    event = NS(is_public=True, status=Event.Status.PUBLISHED, ends_at=case.bounds[1], page_state=Event.PageState.LIVE)
    check(case, patch, lambda at: bool(invoke(event)), (True, True, False), clock=True)


def feedback_gate(case, invoke, patch):
    from apps.events.models import Event
    event = NS(status=Event.Status.COMPLETED, ends_at=case.bounds[1])
    check(case, patch, lambda at: bool(invoke(event, NS(is_open=True))), (False, True, True), clock=True)
    assert not invoke(event, NS(is_open=False))


def reservation_state(case, invoke, patch):
    from apps.bookings.models import Booking
    end, status = case.bounds[1], Booking.Status

    def booking(value):
        return NS(Status=status, status=value, ends_at=end, space=NS(is_active=True))
    check(case, patch, lambda at: invoke(booking(status.CONFIRMED)), ("confirmed", "historical", "historical"), clock=True)
    freeze(patch, end)
    assert invoke(booking(status.PENDING)) == "unavailable"  # an ended pending request is never a live reservation
    freeze(patch, end - EDGE)
    assert invoke(booking(status.PENDING)) == "pending"


def coverage(case, invoke, patch, *, flag):
    start, end = case.bounds
    booking = NS(starts_at=start, ends_at=end)
    yes, no = (True, False) if flag else ("covers", "not_covered")
    check(case, patch, lambda at: invoke(NS(starts_at=start, ends_at=at), booking), (yes, yes, no))
    assert invoke(NS(starts_at=start - EDGE, ends_at=end), booking) == no


def interval_cover(case, invoke, patch):
    start, end = case.bounds
    windows = [{"starts_at": stamp(start), "ends_at": stamp(end)}]
    check(case, patch, lambda at: invoke(windows, start, at), (True, True, False))
    assert invoke(windows, start - EDGE, end) is False


def event_date(case, invoke, patch):
    previous = (case.date - timedelta(days=1)).isoformat()
    for at, want in zip(edges(case, 0), (previous, case.date.isoformat(), case.date.isoformat()), strict=True):
        got = invoke(NS(pk=1, event_date_revision=3, timezone_name="America/New_York", starts_at=at))
        assert got["as_of_date"] == want, at  # the date is the event's local day, not the UTC day


def peoples_choice(case, invoke, patch):
    end, day = case.bounds[1], timedelta(days=1)
    opening = NS(enabled=True, opens_at=end, closes_at=end + day)
    check(case, patch, lambda at: invoke(opening, None, now=at), ("scheduled", "open", "open"))
    closing = NS(enabled=True, opens_at=end - day, closes_at=end)
    check(case, patch, lambda at: invoke(closing, None, now=at), ("open", "closed", "closed"))
    assert invoke(closing, object(), now=end) == "published" and invoke(None, None, now=end) == "off"


def whatsapp_inbound(case, invoke, patch):
    now, second = case.bounds[1], timedelta(seconds=1)
    for offset, want in ((-1, now - second), (300, now), (301, None)):  # skew is clamped to now, beyond it refused
        assert invoke(str(int(now.timestamp()) + offset), now=now) == want, offset
    assert invoke("12ab", now=now) is None


def provider_stamp(case, invoke, patch):
    now = case.bounds[1]
    freeze(patch, now)
    for offset, accepted in ((299, True), (300, True), (301, False)):
        got = invoke(str(int(now.timestamp()) + offset))
        assert (got == now + timedelta(seconds=offset)) if accepted else got is None, offset


def signing_grace(case, invoke, patch):
    class Destination:
        previous_signing_secret, previous_secret_valid_until = "", None

        def get_signing_secret(self):
            return "whsec_old"

        def set_previous_signing_secret(self, value):
            self.previous_signing_secret = value

        def set_signing_secret(self, value):
            self.current = value
    row = Destination()
    fresh = invoke(row, grace_hours=24, now=case.now)
    assert row.current == fresh != "whsec_old" and row.previous_signing_secret == "whsec_old"
    assert row.previous_secret_valid_until - case.now == timedelta(hours=24)  # elapsed time, never "tomorrow"
    stale = Destination()
    invoke(stale, grace_hours=0, now=case.now)
    assert stale.previous_secret_valid_until is None


def occurrence_start(case, invoke, patch):
    local = datetime.combine(case.date, datetime.min.time())
    series = NS(recurrence_timezone="America/New_York", duration_minutes=90)

    def event(wall):
        return NS(series=series, series_occurrence_key=f"occ:{wall:%Y%m%dT%H%M%S}")
    start = invoke(event(local), "starts_at")
    assert start == case.bounds[0] and invoke(event(local), "ends_at") == start + timedelta(minutes=90)
    assert invoke(event(local), "registration_cutoff_at") is None
    assert invoke(event(local), "timezone_name") == "America/New_York"
    odd = {"spring": (datetime(2024, 3, 10, 2, 30), "2024-03-10T07:30:00+00:00"),  # nonexistent wall time: fold=0 -> EST
           "fall": (datetime(2024, 11, 3, 1, 30), "2024-11-03T05:30:00+00:00")}  # repeated wall time: fold=0 -> EDT
    if case.name in odd:
        wall, literal = odd[case.name]
        assert invoke(event(wall), "starts_at").isoformat() == literal


_WITNESSES = (
    ("events.services_core", "_may_promote", may_promote),
    ("events.mentoring.round_workflow", "require_lease", lease_gate),
    ("events.hackathons.team_workflow", "require_forming", forming_gate),
    ("events.submissions.stage_judge_reminders", "phases_due", judge_phases),
    ("events.staged_forms.object_capture", "disposition", partial(retention_states, live_state="attached")),
    ("events.submissions.retention", "capture_disposition", partial(retention_states, live_state="ready")),
    ("events.services_bulk_invites", "_email_navigation_available", listed_gate),
    ("events.services_feedback", "_submission_ready", feedback_gate),
    ("events.views_booking_decision", "_reservation_state", reservation_state),
    ("events.views_booking_decision", "_coverage", partial(coverage, flag=False)),
    ("events.booking_decision_service", "_covers", partial(coverage, flag=True)),
    ("events.mentoring.policy", "covers_interval", interval_cover),
    ("events.hackathons.api_context", "event_context", event_date),
    ("events.judging.peoples_choice", "state", peoples_choice),
    ("integrations.notification_wa_window", "inbound_time", whatsapp_inbound),
    ("integrations.notification_callback_times", "provider_time", provider_stamp),
    ("integrations.webhook_secrets", "rotate_signing_secret", signing_grace),
    ("events.services_series_templates", "occurrence_inherited_value", occurrence_start),
)


def adapter(operation, witness):
    def exercise(invoke, scenario, patch):
        witness(scenario, invoke, patch)
    return callable_case(operation, exercise)


CASES = {key(module, name): adapter(key(module, name), witness) for module, name, witness in _WITNESSES}
DATABASE_CASES = set()

# These functions read no clock any more: they leave the census registry and keep running as ordinary tests
# (test_moved_time_rules_census_D04.py). Where each rule is read now is named beside it.
MOVED_CASES = {operation: CASES.pop(operation) for operation in (
    "apps/events/hackathons/team_workflow.py::require_forming",  # team_workflow.roster_is_open
)}
MOVED_DATABASE = set(MOVED_CASES) & set(globals().get("DATABASE_CASES", ()))
DATABASE_CASES = set(globals().get("DATABASE_CASES", ())) - set(MOVED_CASES)
