"""Decision 627 (second pass): the per-day usage counters in limits_usage count the SPACE's local day.

The clock sits at 23:30 New York on 10 Mar 2024 (03:30 UTC on the 11th). That is also the US spring-forward
day, so the local day is 23 hours: [2024-03-10 05:00Z, 2024-03-11 04:00Z). Rows are stamped on both sides of
each edge; the expected count is a literal from the rule, never read back from the code under test.
"""
from datetime import datetime, timedelta, timezone as dt_timezone
from unittest.mock import patch

import pytest
from django.utils import timezone

from tests.return_helpers import make_space, make_user

pytestmark = pytest.mark.django_db
# guest_pass_window_ordered: a pass must end after it starts.
WINDOW = timedelta(minutes=1)
INSTANT = datetime(2024, 3, 11, 3, 30, tzinfo=dt_timezone.utc)
# (stamp, inside the local day of 10 Mar?) around both edges; the UTC day of INSTANT (the 11th) would
# wrongly keep the last row and drop the second one.
STAMPS = [
    (datetime(2024, 3, 10, 4, 59, tzinfo=dt_timezone.utc), False),  # 23:59 EST on the 9th
    (datetime(2024, 3, 10, 5, 0, tzinfo=dt_timezone.utc), True),    # 00:00 EST on the 10th
    (datetime(2024, 3, 11, 3, 59, tzinfo=dt_timezone.utc), True),   # 23:59 EDT on the 10th
    (datetime(2024, 3, 11, 4, 0, tzinfo=dt_timezone.utc), False),   # 00:00 EDT on the 11th
]


@pytest.fixture
def space(monkeypatch):
    space = make_space("day-627b")
    space.timezone = "America/New_York"
    space.save(update_fields=["timezone"])
    monkeypatch.setattr(timezone, "now", lambda: INSTANT)
    return space


def test_guest_pass_counter_counts_the_local_day(space):
    from apps.makerspaces.limits_usage import _guest_passes
    from apps.makerspaces.models import GuestPass

    for index, (stamp, _inside) in enumerate(STAMPS):
        holder = make_user(f"gp-627b-{index}")
        # created_at is frozen by a DB trigger, so stamp it at insert (auto_now_add), never by UPDATE.
        with patch("django.utils.timezone.now", return_value=stamp):
            GuestPass.objects.create(
                makerspace=space, holder=holder, kind=GuestPass.Kind.DAY, valid_from=stamp,
                valid_until=stamp + WINDOW, pass_date=stamp.date(), status=GuestPass.Status.REVOKED,
            )
    assert _guest_passes(space) == 2  # revoked rows still count; only the two inside the local day


def test_guest_pass_counter_ignores_other_spaces(space):
    from apps.makerspaces.limits_usage import _guest_passes
    from apps.makerspaces.models import GuestPass

    other = make_space("day-627b-other")
    holder = make_user("gp-627b-other")
    stamp = STAMPS[1][0]
    with patch("django.utils.timezone.now", return_value=stamp):
        GuestPass.objects.create(makerspace=other, holder=holder, kind=GuestPass.Kind.DAY,
                                 valid_from=stamp, valid_until=stamp + WINDOW, pass_date=stamp.date())
    assert _guest_passes(space) == 0


def test_machine_service_submit_counter_counts_the_local_day(space):
    from apps.machines.models import MachineServiceRequest, ServiceBucket
    from apps.makerspaces.limits_usage import _machine_service_submit
    from tests.test_warranty import make_machine

    machine = make_machine(space)
    bucket = ServiceBucket.objects.create(machine=machine, name="Queue 627b")
    member = make_user("svc-627b")
    for index, (stamp, _inside) in enumerate(STAMPS):
        row = MachineServiceRequest.objects.create(
            makerspace=space, bucket=bucket, assigned_machine=machine, requester=member, member=member,
            title=f"Job {index}",
        )
        MachineServiceRequest.objects.filter(pk=row.pk).update(created_at=stamp)
    assert _machine_service_submit(space) == 2


def test_local_day_bounds_for_is_the_23_hour_spring_forward_day(space):
    from apps.makerspaces.limits_usage import _local_day_bounds_for

    assert _local_day_bounds_for(space) == (
        datetime(2024, 3, 10, 5, 0, tzinfo=dt_timezone.utc),
        datetime(2024, 3, 11, 4, 0, tzinfo=dt_timezone.utc),
    )
