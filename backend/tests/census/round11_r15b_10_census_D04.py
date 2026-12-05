"""Round 15 lane B shard 10 (decisions 760, 898): maintenance reminders on the space's LOCAL days.

A "due soon" notice is due at the local midnight of ``next_due - 1 day`` and an "overdue" one at the local midnight of ``next_due + 1 day`` (``local_day_bounds``, DST-aware); a "due soon"
notice stops being valid the moment the space's local date passes ``next_due``. The schedule row, the switch and the notification policy are stand-ins; the real ``due_at`` /
``to_local`` / ``local_day_bounds`` and the functions' own comparisons decide. Oracle: local midnights built with ``zoneinfo``.

* ``maintenance.reminders_subjects._build``    the reminder message exists only for the matching due instant, and a due-soon one is dropped from the first instant of the day after ``next_due``
* ``maintenance.reminders_subjects.eligible``  the queued notice is eligible from its due instant (inclusive) and a due-soon one never after the local day of ``next_due``
"""
from datetime import UTC, datetime, time, timedelta
from types import SimpleNamespace as NS
from zoneinfo import ZoneInfo

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r15b_world_census_D04 import space_of
from tests.census.scenarios_census_D04 import EDGE, key

DAY = timedelta(days=1)


def _local_midnight(case, offset):
    return datetime.combine(case.date + offset * DAY, time(0), tzinfo=ZoneInfo("America/New_York")).astimezone(UTC)


def _row(case):
    return NS(pk=1, next_due=case.date, is_active=True, subject_type="inventory_asset", asset=NS(name="Drill"), product=None, room=None,
              description="Service")


def _build(operation):
    def exercise(invoke, case, patch):
        from apps.maintenance import reminders_subjects as module
        row = _row(case)
        patch.setattr(module, "current", lambda space, reminder, area: row)
        space = space_of(case)

        def message(kind, due, now):
            reminder = NS(kind=kind, offset_seconds=0, subject="1:" + case.day, due_at=due)
            return invoke(space, reminder, now, None, area="items")
        soon, overdue = _local_midnight(case, -1), _local_midnight(case, 1)
        end = case.bounds[1]
        assert message("due_soon", soon, end - EDGE).event == "due_soon"
        assert message("due_soon", soon, end) is None  # the local date is now past next_due
        assert message("due_soon", soon + EDGE, end - EDGE) is None  # not the occurrence this reminder was scheduled for
        assert message("overdue", overdue, end).event == "overdue"
        assert message("overdue", overdue, overdue + 30 * DAY).event == "overdue"
    return callable_case(operation, exercise)


def _eligible(operation):
    def exercise(invoke, case, patch):
        import django.utils.timezone as clock
        from apps.accounts import rbac
        from apps.maintenance import reminders_subjects as module
        row = _row(case)
        space = space_of(case)
        patch.setattr(rbac, "scope_notification_policy", lambda queryset, **given: NS(filter=lambda **found: NS(first=lambda: row)))
        patch.setattr(module, "feature_enabled", lambda tenant, switch: True)

        def verdict(kind, now):
            event = module.EVENTS[kind]
            envelope = NS(event=event, makerspace_id=1, source_id=1, audience="staff", makerspace=space, revision=module.version(row, event))
            patch.setattr(clock, "now", lambda: now)
            return invoke(envelope)
        end = case.bounds[1]
        soon, overdue = _local_midnight(case, -1), _local_midnight(case, 1)
        assert [verdict("overdue", overdue - EDGE), verdict("overdue", overdue), verdict("overdue", overdue + DAY)] == [False, True, True]
        assert [verdict("due_soon", soon - EDGE), verdict("due_soon", soon), verdict("due_soon", end - EDGE), verdict("due_soon", end)] == [
            False, True, True, False]
    return callable_case(operation, exercise)


_S = "maintenance.reminders_subjects"
CASES = {
    key(_S, "_build"): _build(key(_S, "_build")),
    key(_S, "eligible"): _eligible(key(_S, "eligible")),
}
