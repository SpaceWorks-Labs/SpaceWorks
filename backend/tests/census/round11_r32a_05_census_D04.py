"""Round 32A shard 05 (decisions 627, 760, 1016): the Schedule window hand-offs, incident follow-ups, scheduled stocktakes, the event funnel and the finance months.

* ``schedule_loans.build_schedule_with_loans`` / ``schedule_comp1.build_schedule_full``  the window is the space's LOCAL first day to the LOCAL midnight after the last day
  (zoneinfo oracle, a 15-day default from the local "today"), and the ONE ``now`` (explicit, else the clock) reaches every layer builder
* ``schedule_comp1.followup_rows``            an open action is listed for ``first <= due_date < last`` local days; it is ``overdue`` from the local midnight that ENDS its due day (on the due day it is ``due``)
* ``stocktake_discipline.dispatch``           the next due day skips whole intervals from the space's LOCAL today (flips at local midnight)
* ``reports_events_programme.project_funnel`` the timeline covers 14 LOCAL days (and the 14 before) of the event's zone; ``end`` is the next local midnight
* ``reports_refunds.build_refunds.add``       a manual refund lands in the LOCAL month of ``refunded_at``
* ``reports_bookkeeping_fy.build_subscription_income``  money collected is placed in the financial year of its LOCAL day (FY starting in the scenario's month)
"""
from collections import Counter
from datetime import datetime, time, timedelta
from decimal import Decimal
from types import SimpleNamespace as NS
from zoneinfo import ZoneInfo

from django.utils import timezone

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world
from tests.census.round11_op_world_census_D04 import fy_start_for, pending_charge, registration
from tests.census.round11_r22b_04_census_D04 import incident_register
from tests.census.round11_r5_world_census_D04 import freeze, tenants
from tests.census.round11_r8_world_census_D04 import new_user, term_of_new_member
from tests.census.scenarios_census_D04 import EDGE, key

HOUR, DAY = timedelta(hours=1), timedelta(days=1)
NY = ZoneInfo("America/New_York")


def midnight(day):
    return datetime.combine(day, time.min, tzinfo=NY)


def _window_checks(invoke, case, patch, seen):
    """The layer builders must see the oracle window and ONE ``now`` (explicit, else the clock)."""
    space, day = case.space(), case.date.isoformat()
    low, high = midnight(case.date), midnight(case.date + DAY)
    invoke(None, space, start=day, end=day, now=case.now)
    assert seen["base"]["now"] == case.now and seen["rows"] == (low, high, case.now), (case.name, seen)
    if "down" in seen:
        assert seen["down"] == (low, high), (case.name, seen["down"])
    seen.clear()
    invoke(None, space, now=case.now)  # default window: the local today through +14 days
    assert seen["rows"][:2] == (low, midnight(case.date + 15 * DAY)), (case.name, seen["rows"])
    clock = case.now + 2 * HOUR  # 01:30 on the NEXT local day
    patch.setattr(timezone, "now", lambda: clock)
    seen.clear()
    invoke(None, space)
    assert seen["rows"] == (midnight(case.date + DAY), midnight(case.date + 16 * DAY), clock) and seen["base"]["now"] == clock, (case.name, seen)


def _recorder(seen):
    def base(actor, space, **given):
        seen["base"] = given
        return {"layers": [], "entries": [], "groups": []}
    return base


def loans_layer(invoke, case, patch):
    from apps.operations import schedule_loans as module
    seen = {}
    patch.setattr(module, "build_schedule", _recorder(seen))
    patch.setattr(module, "loans_available", lambda actor, space: True)
    patch.setattr(module, "loan_rows", lambda actor, space, low, high, now: seen.__setitem__("rows", (low, high, now)) or [])
    _window_checks(invoke, case, patch, seen)


def full_layer(invoke, case, patch):
    from apps.operations import schedule_comp1 as module
    seen = {}
    patch.setattr(module, "build_schedule_with_loans", _recorder(seen))
    patch.setattr(module, "downtime_available", lambda actor, space: True)
    patch.setattr(module, "followups_available", lambda actor, space: True)
    patch.setattr(module, "downtime_rows", lambda actor, space, low, high: seen.__setitem__("down", (low, high)) or [])
    patch.setattr(module, "followup_rows", lambda actor, space, low, high, now: seen.__setitem__("rows", (low, high, now)) or [])
    _window_checks(invoke, case, patch, seen)


def followups(invoke, case, patch):
    from apps.maintenance.incidents.models import Incident, IncidentAction
    own = tenants(mk_world(case))[0]
    incident_register(own)
    incident = fill(Incident, own.ctx, makerspace=own.space, occurred_at=case.now)
    start, end = case.bounds
    for offset in (-1, 0, 1):
        fill(IncidentAction, own.ctx, incident=incident, description=f"r32a {offset}", due_date=case.date + offset * DAY)
    for now, status in ((start - EDGE, "due"), (start, "due"), (end - EDGE, "due"), (end, "overdue")):
        found = invoke(own.actor, own.space, start, end, now)
        assert [(row["title"], row["status"], row["starts_at"]) for row in found] == [("r32a 0", status, start)], (case.name, now, found)


def stocktake_dispatch(case, patch):
    from django.conf import settings
    from apps.operations.models_stocktake_discipline import StocktakeSchedule
    from apps.operations.stocktake_discipline import dispatch
    own = tenants(mk_world(case))[0]
    patch.setattr(settings, "MANAGED_PLANS_ENABLED", False, raising=False)
    end = case.bounds[1]
    for now, days in ((end - EDGE, 7), (end, 14)):  # 6 days late on the local day D, 7 days late once the local day is D + 1
        row = fill(StocktakeSchedule, own.ctx, makerspace=own.space, name="r32a", interval_days=7, next_due=case.date - 6 * DAY, is_active=True)
        dispatch(own.space, NS(subject=f"{row.pk}:{row.next_due}"), NS(title="r32a", event="stocktake.scheduled"), now, ZoneInfo("UTC"))
        row.refresh_from_db()
        assert row.next_due == case.date - 6 * DAY + timedelta(days=days), (case.name, now, row.next_due)


def failed_stocktake(invoke, case, patch):
    from apps.audit.models import AuditLog
    from apps.operations.models_stocktake_discipline import StocktakeSchedule

    own = tenants(mk_world(case))[0]
    end, due = case.bounds[1], case.date - 6 * DAY
    for at, days in ((end - EDGE, 7), (end, 14), (end + EDGE, 14)):
        row = fill(StocktakeSchedule, own.ctx, makerspace=own.space, name="Failed count", interval_days=7, next_due=due)
        invoke(own.space, row.pk, due, at)
        invoke(own.space, row.pk, due, at)
        row.refresh_from_db()
        assert row.next_due == due + timedelta(days=days)
        logs = AuditLog.objects.filter(makerspace=own.space, target_id=str(row.pk), action="stocktake.schedule_skipped")
        assert list(logs.values_list("meta", flat=True)) == [
            {"reason": "prior_dispatch_failed", "due": due.isoformat(), "next_due": row.next_due.isoformat()}]


def funnel(invoke, case, patch):
    from apps.events.models import Event
    own = tenants(mk_world(case))[0]
    start, end = case.bounds
    first = midnight(case.date - 27 * DAY)  # the start of the previous 14-day period, in local days
    event = fill(Event, own.ctx, makerspace=own.space, title="r32a", starts_at=case.now + 30 * DAY, ends_at=case.now + 31 * DAY,
                 status="published", is_public=True, timezone_name="America/New_York")
    for at in (first - EDGE, first, end - EDGE, end):
        freeze(patch, at)
        registration(event, new_user())
    out = invoke(event, now=case.now)
    timeline = out["timeline"]
    # the row AT ``first`` is the previous period's first local day, the row at ``end - 1us`` is today's last instant; the two outside rows are not counted
    assert (timeline[0]["date"], timeline[0]["previous_count"], timeline[0]["count"]) == ((case.date - 13 * DAY).isoformat(), 1, 0), (case.name, timeline[0])
    assert timeline[-1]["date"] == case.date.isoformat() and timeline[-1]["count"] == 1, (case.name, timeline[-1])
    assert sum(row["count"] + row["previous_count"] for row in timeline) == 2, (case.name, timeline)


def refunds(invoke, case, patch):
    from apps.payments.models import Payment, Refund
    world = mk_world(case)
    start, end = case.bounds
    instants = (start - EDGE, start, end - EDGE, end)
    for at in instants:
        payment = pending_charge(world.base)
        Payment.objects.filter(pk=payment.pk).update(status="paid_offline")  # only an offline-settled payment accepts a manual refund
        payment.refresh_from_db()
        fill(Refund, world.ctx, payment=payment, amount=Decimal("1.000"), currency="usd", status="succeeded", provider="manual", method="cash",
             refunded_at=at, settled_at=at, created_by=world.actor)

    def months(date_range):
        return Counter({row["month"]: row["count"] for row in invoke(world.space.pk, date_range=date_range).records})
    month = lambda at: at.astimezone(NY).strftime("%Y-%m")  # noqa: E731
    assert months(None) == Counter(month(at) for at in instants), (case.name, months(None))
    assert months((start, end)) == Counter({month(start): 2}), (case.name, months((start, end)))


def refunds_case(case, patch):
    from apps.operations.reports_refunds import build_refunds
    refunds(build_refunds, case, patch)


def subscription_income(invoke, case, patch):
    from apps.operations.reports_bookkeeping_fy import fy_name
    from apps.payments.models import Payment
    world = mk_world(case)
    own = tenants(world)[0]
    start, end = case.bounds
    fy_month = (case.date + DAY).month  # the financial year turns on the local midnight that ends the scenario day when it is a month start
    world.space.financial_year_start_month = fy_month
    world.space.save(update_fields=["financial_year_start_month"])
    instants = (start - EDGE, start, end - EDGE, end)
    for at in instants:
        payment = pending_charge(world.base)
        term = term_of_new_member(own, at)  # payment_one_per_subject: each payment needs its own term
        Payment.objects.filter(pk=payment.pk).update(status="paid_online", subject_type="membership_term", subject_id=term.pk, updated_at=at)
    found = Counter()
    for row in invoke(world.space.pk).records:
        found[row["financial_year"]] += row["collected"]
    expected = Counter()
    for at in instants:
        expected[fy_name(fy_start_for(at, fy_month))] += Decimal("5.00")
    assert found == expected, (case.name, found, expected)


_L, _C, _S = "operations.schedule_loans", "operations.schedule_comp1", "operations.stocktake_discipline"
CASES = {
    key(_L, "build_schedule_with_loans"): callable_case(key(_L, "build_schedule_with_loans"), loans_layer),
    key(_C, "build_schedule_full"): callable_case(key(_C, "build_schedule_full"), full_layer),
    key(_C, "followup_rows"): callable_case(key(_C, "followup_rows"), followups),
    key(_S, "_advance_schedule"): stocktake_dispatch,
    key(_S, "_advance_failed_schedule"): callable_case(key(_S, "_advance_failed_schedule"), failed_stocktake),
    key("operations.reports_events_programme", "project_funnel"): callable_case(key("operations.reports_events_programme", "project_funnel"), funnel),
    key("operations.reports_refunds", "build_refunds.add"): refunds_case,  # a nested closure: driven through its owner, build_refunds
    key("operations.reports_bookkeeping_fy", "build_subscription_income"): callable_case(key("operations.reports_bookkeeping_fy", "build_subscription_income"), subscription_income),
}
DATABASE_CASES = {name for name in CASES if "schedule_loans" not in name and "build_schedule_full" not in name}
