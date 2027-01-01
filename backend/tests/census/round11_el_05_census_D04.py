"""Round 11 lane ``el``, round 3, shape E: notices/validators that print or compare a stored instant.

Same contract and helpers as shard 04. Notification builders are called with ``fanout`` / the mail sender replaced
by a recorder, so the proof reads the exact text the borrower or member would receive: it must print the space's
local wall time (the minute before local midnight reads 23:59, the instant itself 00:00 of the next day).
"""
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace as NS
from zoneinfo import ZoneInfo

from django.utils.formats import date_format

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_el_02_census_D04 import NY, edges, stamp
from tests.census.round11_el_03_census_D04 import swap
from tests.census.round11_el_04_census_D04 import DAY, day_edges, local, named_space
from tests.census.scenarios_census_D04 import EDGE, key

WALL = "%Y-%m-%d %H:%M %Z"


def recorder(**values):
    return {"fanout": lambda **kwargs: kwargs, "local_link": lambda space, area: "/m", **values}


def loan_renewed(case, invoke, patch):
    swap(patch, "apps.hardware_requests.notifications_loans", **recorder(_renewal_revision=lambda row: "1"))
    for at, _ in day_edges(case):
        row = NS(makerspace=named_space(case), return_due_at=at, pk=1, requester=None,
                 anonymous_idempotency_key_fingerprint="")
        assert local(at).strftime(WALL) in invoke(row, by_staff=False)["own"]()["text"], at


def waitlist_offer(case, invoke, patch):
    swap(patch, "apps.hardware_requests.notifications_loans", **recorder(_entry_revision=lambda row: "1"))
    for at, _ in day_edges(case):
        entry = NS(makerspace=named_space(case), offer_expires_at=at, product=NS(name="Tool"), pk=1, user=None)
        assert local(at).strftime(WALL) in invoke(entry)["own"]()["text"], at


def pickup_expiring(case, invoke, patch):
    swap(patch, "apps.hardware_requests.pickup_reminders", **recorder(_revision=lambda row: "1"))
    for at, _ in day_edges(case):
        row = NS(makerspace=named_space(case), pickup_until=at, pk=1, requester=None,
                 anonymous_idempotency_key_fingerprint="")
        assert local(at).strftime(WALL) in invoke(row)["own"]["text"], at


def due_changed(case, invoke, patch):
    swap(patch, "apps.hardware_requests.notification_outcomes", fanout=lambda **kwargs: kwargs)
    swap(patch, "apps.hardware_requests.notification_outcome_contact", notify=lambda *args: None)
    for at, _ in day_edges(case):
        row = NS(pk=1, makerspace=case.space(), requester=None, anonymous_idempotency_key_fingerprint="")
        receipt = NS(meta={"old_due_at": stamp(at - DAY), "return_due_at": stamp(at)}, pk=1, event_uuid="u")
        context = invoke(row, receipt)["context"]
        assert context["new_due"] == local(at).strftime(WALL) and context["old_due"] == local(at - DAY).strftime(WALL), at


def order_notice(case, invoke, patch):
    for at, day in day_edges(case):
        order = NS(series_id=None, event=NS(title="Workshop"), currency="usd", total=5, pk=1, makerspace=case.space())
        _, text = invoke(order, "pass_occurrence_cancelled",
                         {"event": NS(starts_at=at, timezone_name="America/Los_Angeles"), "due": None})
        there = at.astimezone(ZoneInfo("America/Los_Angeles"))
        assert f"The {there:%d %b %Y %H:%M %Z} session" in text, at


def cancelled_ticket_offer(case, invoke, patch):
    sent = {}
    swap(patch, "apps.operations.notifications_p2", direct_mail_unless_routed=lambda **kwargs: sent.update(kwargs))
    swap(patch, "apps.events.transfers", accept_url=lambda token, space: "/accept")
    for at, day in day_edges(case):
        transfer = NS(registration=NS(event=NS(title="Show", timezone_name="America/Los_Angeles")), makerspace=named_space(case), expires_at=at,
                      from_member=NS(display_name="Ada", get_full_name=lambda: "Ada L"), token_digest="d" * 20,
                      to_email="to@example.test")
        invoke(transfer, "token")
        there = at.astimezone(ZoneInfo("America/Los_Angeles"))
        assert f"The offer ends on {date_format(there, 'DATETIME_FORMAT')} {there:%Z}." in sent["text"], at


def certificate_public(case, invoke, patch):
    swap(patch, "apps.events.certificates.verification", verified_row=lambda vid, request: ROW[0],
         public_holder_name=lambda row: "Ada")
    swap(patch, "apps.events.certificates.merge", frozen_merge=lambda row: {}, kind_title=lambda kind: "Kind")
    ROW = []
    for at, day in day_edges(case):
        ROW[:] = [NS(event_title="Event", event_starts_at=at, event_timezone_name="America/New_York", status="active",
                     issuer_name="Space", revocation_reason="", kind="participant", holder_name_public=False,
                     serial=1, sha256="x")]
        assert invoke("v", None)["date"] == day, at


def answers_locked(case, invoke, patch):
    swap(patch, "apps.events.hackathons.admission_answers", ports=lambda: NS(forms=NS(lock_answers_locked=lambda **kw: None)),
         record=lambda *args, **kwargs: None)
    for at, day in day_edges(case):
        ctx = NS(event=NS(event_date_revision=3, starts_at=at, timezone_name="America/New_York"), locks=None)
        application = NS(answer_locked_at=None, version=1, save=lambda **kwargs: None)
        invoke(ctx, application, at=case.now)
        assert application.answer_as_of_date == day and application.answer_event_date_revision == 3, at


def hosted_window(case, invoke, patch):
    from apps.events.programme.analytics_org import WINDOW_DAYS
    assert WINDOW_DAYS == 180  # the length itself: a changed number fails
    from apps.events.programme import analytics_org
    swap(patch, "apps.events.programme.analytics_org", returning_share=lambda window: {})

    class Rows:
        seen = []

        def filter(self, **kwargs):
            self.seen.append(kwargs)
            return self

        def annotate(self, **kwargs):
            return self

        def order_by(self, *args):
            return self

        def __getitem__(self, item):
            return []
    now = case.bounds[1]
    rows = Rows()
    invoke(rows, now=now)
    assert rows.seen[0] == {"starts_at__gte": now - timedelta(days=analytics_org.WINDOW_DAYS), "starts_at__lte": now}


def live_doors(case, invoke, patch):
    swap(patch, "apps.events.programme.live", event_authority=NS(require=lambda *args: None),
         aggregate=lambda event, actor: {}, attendance_times=lambda event, **kwargs: [],
         EventCheckInEvent=NS(objects=NS(filter=lambda **kwargs: NS(exists=lambda: False))))
    start = case.bounds[1]
    event = NS(starts_at=start, ends_at=start + timedelta(hours=3),
               registrations=NS(values_list=lambda *args: NS(annotate=lambda **kwargs: [])))
    opens = start - timedelta(hours=2)  # the console is available two elapsed hours before doors
    for at, active, buckets in zip((opens - EDGE, opens, opens + EDGE), (False, True, True), (0, 1, 1), strict=True):
        got = invoke(event, actor=None, now=at)
        assert got["active"] is active and len(got["arrivals"]) == buckets and got["available_from"] == opens, at
    assert invoke(event, actor=None, now=start)["seconds_until_doors"] == 0


def policy_instants(case, invoke, patch):
    end = case.bounds[1]
    event = NS(ends_at=end)

    def verdict(value):
        try:
            invoke(value, event=event)
        except Exception:
            return "refused"
        return "ok"
    assert [verdict({"claim_due_at": at}) for at in edges(case)] == ["refused", "refused", "ok"]  # due must follow the end
    window = lambda at: {"request_opens_at": end, "request_closes_at": at}
    assert [verdict(window(at)) for at in edges(case)] == ["refused", "refused", "ok"]  # closes strictly after it opens
    assert verdict({"claim_due_at": datetime(2030, 1, 1)}) == "refused"  # a naive instant is never a deadline


def follow_availability(case, invoke, patch):
    end = case.bounds[1]
    swap(patch, "apps.inventory.notify_me", require_active_member=lambda user, space: None,
         current=lambda space, reminder: NS(ready_at=READY[0], user=None, product=NS(name="Tool"), product_id=1))
    swap(patch, "apps.inventory.notifications_p2", watch_audience_allowed=lambda user, space, product_id: True)
    READY = [end]
    for at, want in zip(edges(case), (False, True, False), strict=True):
        READY[0] = at
        got = invoke(case.space(), NS(due_at=end), case.now, NY)
        assert (got is not None) is want, at  # only the reminder minted for THIS availability instant is sent


def series_exception(case, invoke, patch):
    captured = {}
    swap(patch, "apps.events.services_calendar", _icalendar_types=lambda: (None, lambda: NS(add=lambda *args: None), None, None),
         _publicly_listed=lambda event: False, _add_common=lambda component, **kwargs: captured.update(kwargs))
    series = NS(recurrence_timezone="America/New_York", duration_minutes=90, calendar_uid="s", title="T", description="",
                location="", calendar_sequence=0, calendar_updated_at=case.now)
    event = NS(series_occurrence_key=f"occ:{datetime.combine(case.date, datetime.min.time()):%Y%m%dT%H%M%S}",
               calendar_sequence=0, calendar_updated_at=case.now, status="published")
    invoke(series, event)
    assert captured["starts_at"] == case.bounds[0]  # the cancelled public instance keeps its LOCAL wall time
    # PEP 495: == between zones is False for an ambiguous wall time (01:30 on the fall day), so compare the UTC instants.
    assert captured["ends_at"].astimezone(UTC) == case.bounds[0].astimezone(UTC) + timedelta(minutes=90)
    assert captured["status"] == "CANCELLED"


def cutoff_validation(case, invoke, patch):
    from django.core.exceptions import ValidationError

    from apps.events.models import Event
    start = case.bounds[1]

    def verdict(cutoff):
        event = Event(title="Census", starts_at=start, ends_at=start + timedelta(hours=3), timezone_name="America/New_York",
                      registration_cutoff_at=cutoff)
        try:
            invoke(event)
        except ValidationError as error:
            assert "registration_cutoff_at" in error.message_dict
            return "refused"
        return "ok"
    assert [verdict(at) for at in edges(case)] == ["ok", "ok", "refused"]  # a cutoff may equal the start, never follow it


def notice_timing(case, invoke, patch):
    swap(patch, "apps.integrations.operational_notice_settings",
         current=lambda: {"cooldown_seconds": 90, "escalation_seconds": 3600})
    assert invoke() == (timedelta(seconds=90), timedelta(hours=1))  # elapsed spans, never calendar days


_WITNESSES = (
    ("hardware_requests.notifications_loans", "notify_renewed", loan_renewed),
    ("hardware_requests.notifications_loans", "notify_waitlist_offer", waitlist_offer),
    ("hardware_requests.pickup_reminders", "notify_pickup_expiring", pickup_expiring),
    ("hardware_requests.notification_outcomes", "due_changed", due_changed),
    ("events.notices_r2_l6", "_copy", order_notice),
    ("events.transfers", "send_offer", cancelled_ticket_offer),
    ("events.certificates.verification", "project", certificate_public),
    ("events.hackathons.admission_answers", "lock_answers_locked", answers_locked),
    ("events.programme.analytics_org", "hosted_insights", hosted_window),
    ("events.programme.live", "project_live", live_doors),
    ("event_reimbursements.policy", "validate_policy", policy_instants),
    ("inventory.notify_me", "build", follow_availability),
    ("events.services_calendar", "_series_exception", series_exception),
    ("events.models_event", "Event.clean", cutoff_validation),
    ("integrations.operational_notice_settings", "timing", notice_timing),
)


def adapter(operation, witness):
    def exercise(invoke, scenario, patch):
        witness(scenario, invoke, patch)
    return callable_case(operation, exercise)


CASES = {key(module, name): adapter(key(module, name), witness) for module, name, witness in _WITNESSES}
# These four adapters run under ``safe_adapter`` (a savepoint), which needs a database connection: without one the
# savepoint raises, is swallowed, and the adapter returns None.
DATABASE_CASES = {key(module, name) for module, name, _ in _WITNESSES if name in {
    "notify_renewed", "notify_waitlist_offer", "notify_pickup_expiring", "due_changed"}}

# These functions read no clock any more: they leave the census registry and keep running as ordinary tests
# (test_moved_time_rules_census_D04.py). Where each rule is read now is named beside it.
MOVED_CASES = {operation: CASES.pop(operation) for operation in (
    "apps/events/notices_r2_l6.py::_copy",  # makerspaces.local_time.in_zone
    "apps/hardware_requests/notifications_loans.py::notify_waitlist_offer",  # its closure ``own``
)}
MOVED_DATABASE = set(MOVED_CASES) & set(globals().get("DATABASE_CASES", ()))
DATABASE_CASES = set(globals().get("DATABASE_CASES", ())) - set(MOVED_CASES)
