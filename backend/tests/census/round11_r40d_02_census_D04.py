"""Lot D, shard 02: maintenance reminders, outage messages and one hosting refund, no database."""
from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace as NS

import pytest

from tests.census.adapters.d04_callables import callable_case
from tests.census.ad_common_census_D04 import DAY, freeze, register
from tests.census.r40de_rows_census_D04 import Rows, no_transactions
from tests.census.scenarios_census_D04 import EDGE, key

_OPEN_ZONE = {"spring": "EDT"}


def _zone(case):
    return _OPEN_ZONE.get(case.name, "EST")


def _around(case):
    end = case.bounds[1]
    return end - EDGE, end, end + EDGE


def _drain(seen):
    def pick(_result):
        got = list(seen)
        seen.clear()
        return got
    return pick


def reminder_due_instant(case, patch):
    """The reminder is sent from the start of the local day before the due date."""
    from apps.maintenance.incidents import action_notices as notices
    action = NS(due_date=case.date + DAY)
    yield (case.space(), action), {}, case.bounds[0], None


def reminder_built(case, patch):
    """A kept reminder is built only while its stored instant is exactly the one the date asks for."""
    from apps.maintenance.incidents import action_notices as notices
    action = NS(due_date=case.date + DAY, incident_id=1)
    patch.setattr(notices, "_current", lambda space, reminder, now: action)
    patch.setattr(notices, "copy", lambda action, event: ("s", "t"))
    start = case.bounds[0]
    for due_at, built in ((start - EDGE, False), (start, True), (start + EDGE, False)):
        reminder = NS(kind=notices.DUE_SOON, due_at=due_at)
        yield (case.space(), reminder, case.now, None), {}, built, lambda got: got is not None


def current_action(case, patch):
    """"Today" is the space's own day, and the subject's day must still be the action's due day."""
    from apps.maintenance.incidents import action_notices as notices
    days = []
    action = NS(pk=4, due_date=case.date + DAY)
    patch.setattr(notices, "_due_rows", lambda space, today: days.append(today) or Rows([action]))
    reminder = NS(subject=f"4:{case.date + DAY}")
    end = case.bounds[1]
    for now, day in ((end - EDGE, case.date), (end, case.date + DAY)):
        yield (case.space(), reminder, now), {}, (action, [day]), lambda got: (got, _drain(days)(got))
    yield (case.space(), NS(subject=f"4:{case.date}"), end), {}, None, None


def due_rows(case, patch):
    """Open follow-ups due today or tomorrow, of this space only."""
    from apps.maintenance.incidents import action_notices as notices
    patch.setattr(notices.rbac, "scope_for_scheduled_work",
                  lambda rows, makerspace_id=None, field='makerspace_id': rows.filter(**{field: makerspace_id}))

    def row(pk, due, space=123):
        return NS(pk=pk, done_at=None, assignee=1, due_date=due,
                  incident=NS(status=notices.Incident.OPEN_STATUSES[0], makerspace_id=space))

    today = case.date
    patch.setattr(notices.IncidentAction, "objects", Rows([
        row(1, today - DAY), row(2, today), row(3, today + DAY), row(4, today + 2 * DAY), row(5, today, 999)]))
    yield (case.space(), today), {}, [2, 3], lambda found: [r.pk for r in found]


def discovered(case, patch):
    from apps.maintenance.incidents import action_notices as notices
    days = []
    action = NS(reminder_subject="4:x", due_date=case.date + DAY)
    patch.setattr(notices, "_due_rows", lambda space, today: days.append(today) or Rows([]))
    patch.setattr(notices, "unfinished", lambda *a: Rows([action]))
    patch.setattr(Rows, "order_by", lambda self, *names: self)
    end = case.bounds[1]

    def pick(found):
        return [(item.subject, item.due_at) for item in found], _drain(days)(found)

    for now, day in ((end - EDGE, case.date), (end, case.date + DAY)):
        yield (case.space(), now, 5, None), {}, ([("4:x", case.bounds[0])], [day]), pick


def date_rule(case, patch):
    """The due day itself counts."""
    day = case.date
    for next_due, due in ((day - DAY, True), (day, True), (day + DAY, False)):
        yield (NS(trigger="days", next_due=next_due), day), {}, due, None
    yield (NS(trigger="usage", next_due=day), day), {}, False, None


def date_filter(case, patch):
    day = case.date
    rows = Rows([NS(pk=1, trigger="days", next_due=day - DAY), NS(pk=2, trigger="both", next_due=day),
                 NS(pk=3, trigger="days", next_due=day + DAY), NS(pk=4, trigger="usage", next_due=day)])
    yield (day,), {}, [1, 2], lambda q: [r.pk for r in rows.filter(q)]


def sweep_cutoff(case, patch):
    """A repair message unsent for an hour is given up; the sweep uses one instant."""
    from apps.integrations import broadcasts_worker
    from apps.maintenance.repairs import dispatch_sweep as sweep
    seen = []
    patch.setattr(sweep, "_record_kept_answers", lambda now, counts: seen.append(("kept", now)))
    patch.setattr(sweep, "_unsent", lambda cutoff: seen.append(("cutoff", cutoff)) or Rows([]))
    patch.setattr(broadcasts_worker, "recovery_rows", lambda rows, field, name: [])
    for at in _around(case):
        freeze(patch, at)
        yield (), {}, [("kept", at), ("cutoff", at - timedelta(hours=1))], _drain(seen)
        yield (), {"now": case.bounds[0]}, [("kept", case.bounds[0]),
                                            ("cutoff", case.bounds[0] - timedelta(hours=1))], _drain(seen)


def _expected(case):
    """The text for one microsecond before the scenario's next local midnight."""
    return f"{case.day} 23:59 {_zone(case)}"


def staff_outage(case, patch):
    from apps.maintenance.repairs import machine_outage_notices as notices
    texts = []
    no_transactions(patch)
    patch.setattr(notices, "_on", lambda space: True)
    patch.setattr(notices, "_version", lambda event: "1")
    patch.setattr(notices, "staff_link", lambda space, path: path)
    patch.setattr(notices, "fanout", lambda **kwargs: texts.append(kwargs["staff"]["text"]))
    machine = NS(pk=1, name="Lathe", makerspace=case.space())
    bookings = [NS(space_id=2)]

    def pick(_result):
        got = list(texts)
        texts.clear()
        return _expected(case) in got[0]

    yield (machine, bookings, case.bounds[1] - EDGE, NS(pk=3)), {}, True, pick


def booker_outage(case, patch):
    from apps.maintenance.repairs import notify
    patch.setattr(notify, "override_for", lambda **kwargs: nullcontext())
    bodies = []
    patch.setattr(notify, "_email", lambda space, to, subject, body, **kwargs: bodies.append(body))
    space = NS(timezone=case.space().timezone, name="Space")
    booking = NS(pk=1, email="a@x.test", member_id=2)

    def pick(_result):
        return _expected(case) in _drain(bodies)(_result)[0]

    yield (space, booking, "Lathe", case.bounds[1] - EDGE), {"event": "machine_repair"}, True, pick


def room_back(case, patch):
    outage = NS(expected_back_at=case.bounds[1] - EDGE, makerspace=case.space())
    yield (outage,), {}, True, lambda got: _expected(case) in got
    yield (NS(expected_back_at=None, makerspace=case.space()),), {}, "", None


def my_maintenance(case, patch):
    """The member's list reads "today" on the space's own calendar."""
    from apps.maintenance import meters
    from apps.maintenance.models import MaintenanceSchedule
    from apps.maintenance.repairs import views_maintenance as views
    from apps.makerspaces import local_time, platform
    seen = []
    patch.setattr(views, "space_for", lambda user, pk: case.space())
    patch.setattr(views, "require_any", lambda *a: None)
    patch.setattr(views.areas, "on", lambda *a: True)
    patch.setattr(views, "manageable_or_covered_machines", lambda *a: [None])
    patch.setattr(platform, "feature_enabled", lambda *a: False)
    patch.setattr(meters, "with_meter_readings", lambda rows: rows)
    patch.setattr(MaintenanceSchedule, "objects", Rows([NS(next_due=None, id=1, machine=None, is_active=True)]))
    patch.setattr(Rows, "order_by", lambda self, *names: self)
    patch.setattr(views, "_machine_due", lambda row, today, meters_on, calendar_due: seen.append(today))
    patch.setattr(views.svc, "visible_schedules", lambda user, space: [])
    patch.setattr(views, "SubjectScheduleSerializer", lambda rows=None, many=None: NS(data=[]))
    patch.setattr(views, "Response", lambda data, **_more: data)
    end = case.bounds[1]
    for at, day in ((end - EDGE, case.date), (end, case.date + DAY)):
        # ``local_now`` asks the standard library for the time, not ``timezone.now``.
        patch.setattr(local_time, "datetime", NS(now=lambda tz, at=at: at.astimezone(tz)))
        yield (views.MyMaintenanceView(), NS(user="u"), 123), {}, [day], lambda _r: _drain(seen)(_r)


def machine_row(case, patch):
    """No clock of its own: it says overdue for the day it is given."""
    from apps.maintenance.meters import calendar_due
    day = case.date

    def row(next_due):
        return NS(pk=1, machine_id=2, machine=NS(name="m"), description="d", next_due=next_due, trigger="days",
                  usage_hours=None, job_count=None, blocks_use=False)

    for next_due, overdue in ((day - DAY, True), (day, True), (day + DAY, False)):
        yield (row(next_due), day, False, calendar_due), {}, overdue, lambda got: got["overdue"]


def refund_reading(invoke, case, patch):
    """A refund the provider does not list is unconfirmed after an hour; a list unreadable for a day since the last
    good reading is told; a made refund is read once a day for 45 days."""
    from apps.managed_hosting import extra_payments as module
    end = case.bounds[1]
    finished, locks, readings = [], [], {}
    patch.setattr(module, "_finish", lambda actor, invoice, reference, outcome, **kw: finished.append(outcome))
    patch.setattr(module, "cache", NS(add=lambda key, value, timeout: locks.append(timeout) or True,
                                      get=readings.get, set=lambda key, value, timeout: readings.update({key: value})))
    freeze(patch, end)

    def follow(item, read):
        finished.clear()
        patch.setattr(module, "_item", lambda invoice, reference: item)
        patch.setattr(module, "_read", read)
        invoke("settings", NS(pk=1), "ref")
        return list(finished)

    def unreadable(settings_row, item):
        raise RuntimeError("no list")

    steps = (-EDGE, timedelta(0), EDGE)
    for step, outcome in zip(steps, ("unconfirmed", "unconfirmed", "none")):
        silent = {"pending": True, "requested_at": end - timedelta(hours=1) + step}
        assert follow(silent, lambda *a: "none") == [outcome], (case.name, step)
    for step, told in zip(steps, (True, True, False)):  # a day without an answer since the request
        with pytest.raises(RuntimeError):
            follow({"pending": True, "requested_at": end - timedelta(days=1) + step}, unreadable)
        assert finished == (["unreadable"] if told else []), (case.name, step)
    for step, told in zip(steps, (True, True, False)):  # and since the last good reading, when there was one
        readings["hosting-extra-read:a1"] = end - timedelta(days=1) + step
        with pytest.raises(RuntimeError):
            follow({"pending": True, "attempt": "a1", "requested_at": end - timedelta(days=9)}, unreadable)
        assert finished == (["unreadable"] if told else []), (case.name, step)
    assert follow({"pending": True, "attempt": "a2", "requested_at": end}, lambda *a: "done") == ["done"]
    assert readings["hosting-extra-read:a2"] == end, case.name  # a good reading is remembered
    for step, read in zip(steps, (False, True, True)):
        made = {"refunded": True, "reference": "ref", "own_failed": True,
                "refunded_at": end - timedelta(days=45) + step}
        assert follow(made, lambda *a: "failed") == (["reversed"] if read else []), (case.name, step)
    assert locks == [23 * 60 * 60] * 2, (case.name, locks)


CASES = register((
    ("maintenance.incidents.action_notices", "_remind_at", reminder_due_instant),
    ("maintenance.incidents.action_notices", "_build", reminder_built),
    ("maintenance.incidents.action_notices", "_current", current_action),
    ("maintenance.incidents.action_notices", "_due_rows", due_rows),
    ("maintenance.incidents.action_notices", "_discover", discovered),
    ("maintenance.meters", "calendar_due", date_rule),
    ("maintenance.meters", "calendar_due_q", date_filter),
    ("maintenance.repairs.dispatch_sweep", "fail_unsent_messages", sweep_cutoff),
    ("maintenance.repairs.machine_outage_notices", "staff_notice", staff_outage),
    ("maintenance.repairs.notify", "_booker_email", booker_outage),
    ("maintenance.repairs.room_outage_notices", "_back", room_back),
    ("maintenance.repairs.views_maintenance", "MyMaintenanceView.get", my_maintenance),
    ("maintenance.repairs.views_maintenance", "_machine_due", machine_row),
))
CASES[key("managed_hosting.extra_payments", "follow_refund")] = callable_case(
    key("managed_hosting.extra_payments", "follow_refund"), refund_reading)
