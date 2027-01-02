"""Round 12 shard 15 (decisions 832, 898): local-calendar report helpers - month / week / day buckets, financial-year split and payment ageing.

Every expectation is computed independently with ``zoneinfo`` from the New York scenario day, never from the code under test:

* ``reports_common.period_expression`` / ``member_usage_service._counts``  rows stored one microsecond before and exactly AT the next local midnight land in the LOCAL day / ISO week
  (Monday) / month of that instant: the day flips at local midnight (never the UTC midnight), the week and month flip with it on the scenarios that cross them
* ``reports_bookkeeping_fy._split_by_fy``  a term is spread over its LOCAL days: a two-day term whose second day opens a financial year splits one day to each year
  (``financial_year_start_month`` set so the boundary is the scenario's next local midnight where that is the 1st of a month, otherwise the term stays in one year)
* ``reports_payments_ageing.build_payments_ageing``  a pending charge ages in LOCAL days since ``due_at``: due 30 local days before the scenario day it is "0-30" while the clock is on the
  scenario day and "31-60" from the next local midnight
"""
from collections import Counter
from datetime import datetime, time, timedelta
from decimal import Decimal
from types import SimpleNamespace as NS
from zoneinfo import ZoneInfo

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world, stamp
from tests.census.round11_r5_world_census_D04 import tenants
from tests.census.round11_r8_world_census_D04 import loan
from tests.census.scenarios_census_D04 import EDGE, key

NY = ZoneInfo("America/New_York")
DAY = timedelta(days=1)


def _local(instant):
    return instant.astimezone(NY).date()


def _truncated(value, grain):
    day = _local(value)
    if grain == "day":
        return day
    if grain == "week":
        return day - timedelta(days=day.weekday())
    return day.replace(day=1)


def period(invoke, case, patch):
    from apps.hardware_requests.models import HardwareRequest
    end = case.bounds[1]
    own = tenants(mk_world(case))[0]
    for instant in (end - EDGE, end):
        loan(own, instant, field="issued_at")
    rows = HardwareRequest.objects.filter(makerspace=own.space)
    for grain in ("day", "week", "month"):
        got = Counter(row["period"].astimezone(NY).date() for row in
                      rows.annotate(period=invoke("issued_at", grain, makerspace=own.space)).values("period"))
        assert got == Counter(_truncated(instant, grain) for instant in (end - EDGE, end)), (case.name, grain)


def counts(invoke, case, patch):
    from apps.hardware_requests.models import HardwareRequest
    end = case.bounds[1]
    own = tenants(mk_world(case))[0]
    for instant in (end - EDGE, end):
        loan(own, instant, field="issued_at")
    got = invoke(HardwareRequest.objects.filter(makerspace=own.space), "issued_at", own.space)
    assert got == Counter(_truncated(instant, "month").isoformat() for instant in (end - EDGE, end)), case.name


def split_by_fy(invoke, case, patch):
    start = datetime.combine(case.date, time.min, tzinfo=NY)
    ends = datetime.combine(case.date + 2 * DAY, time.min, tzinfo=NY)
    boundary = (case.date + DAY).day == 1
    space = NS(timezone="America/New_York", financial_year_start_month=(case.date + DAY).month if boundary else 4)
    got = invoke(space, Decimal("10"), "USD", start, ends)
    assert sorted(got.values()) == ([Decimal("5"), Decimal("5")] if boundary else [Decimal("10")]), case.name


def ageing(invoke, case, patch):
    from apps.payments.models import Payment
    end = case.bounds[1]
    own = tenants(mk_world(case))[0]
    due = datetime.combine(case.date - 30 * DAY, time(12), tzinfo=NY)
    row = fill(Payment, own.ctx, makerspace=own.space, status="pending", amount=Decimal("10"), currency="usd", due_at=due)
    stamp(row, created_at=due - DAY)
    for shift, bucket in ((-EDGE, "0-30"), (timedelta(0), "31-60")):
        records = invoke(own.space.pk, now=end + shift, actor=own.actor).records
        counted = {record["age_bucket"] for record in records if record["payment_count"]}
        assert counted == {bucket}, (case.name, shift, counted)


_C, _U, _F, _A = "operations.reports_common", "makerspaces.member_usage_service", "operations.reports_bookkeeping_fy", "operations.reports_payments_ageing"
CASES = {
    key(_C, "period_expression"): callable_case(key(_C, "period_expression"), period),
    key(_U, "_counts"): callable_case(key(_U, "_counts"), counts),
    key(_F, "_split_by_fy"): callable_case(key(_F, "_split_by_fy"), split_by_fy),
    key(_A, "build_payments_ageing"): callable_case(key(_A, "build_payments_ageing"), ageing),
}
DATABASE_CASES = {key(_C, "period_expression"), key(_U, "_counts"), key(_A, "build_payments_ageing")}
