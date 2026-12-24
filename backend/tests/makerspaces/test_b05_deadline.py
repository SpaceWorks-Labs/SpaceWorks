"""One deadline for the message, the screen and the checks: the end of a local day (decision 2319)."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from apps.makerspaces.membership_plan_promise import deadline, last_moment


@pytest.mark.parametrize("zone", ["Pacific/Kiritimati", "Pacific/Pago_Pago", "Europe/London"])
@pytest.mark.parametrize("raised", [datetime(2027, 3, 20, 15, 0), datetime(2027, 10, 25, 0, 30)])  # over a clock change
def test_the_promise_ends_at_the_end_of_the_fourteenth_local_day(zone, raised):
    local = raised.replace(tzinfo=ZoneInfo(zone))
    payment = SimpleNamespace(created_at=local.astimezone(timezone.utc), due_at=None,
                              makerspace=SimpleNamespace(timezone=zone))
    shown = last_moment(payment).astimezone(ZoneInfo(zone))
    assert shown.date() == local.date() + timedelta(days=14)
    assert (shown.hour, shown.minute) == (23, 59)
    assert deadline(payment).astimezone(ZoneInfo(zone)).date() == shown.date() + timedelta(days=1)


def test_a_later_due_day_moves_the_end_and_an_earlier_one_does_not():
    space = SimpleNamespace(timezone="UTC")
    raised = datetime(2027, 1, 1, 12, tzinfo=timezone.utc)
    later = SimpleNamespace(created_at=raised, due_at=raised + timedelta(days=30), makerspace=space)
    earlier = SimpleNamespace(created_at=raised, due_at=raised, makerspace=space)
    assert deadline(later) == datetime(2027, 2, 1, tzinfo=timezone.utc)
    assert deadline(earlier) == datetime(2027, 1, 16, tzinfo=timezone.utc)
