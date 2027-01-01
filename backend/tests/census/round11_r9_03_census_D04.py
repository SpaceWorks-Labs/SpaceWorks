"""Round 11 round-9 shard 03 (decision 832): plain-object witnesses and the minute / absolute-day windows.

Shape: the function reads ONE clock and ONE stored instant (or a date) and decides. Every oracle is an aware UTC instant or a
``zoneinfo``-derived bound built from the scenario literals, never from the function under test. The clock sits at the
local day START, at ``end - 1us`` and at ``end`` of each scenario (``clocks``).

* ``reauthentication.require_recent_reauth``  fresh while ``now - 10 min <= auth_time <= now``: inclusive at both ends,
  refused one microsecond past either (an absolute window, so a DST day neither stretches nor shrinks it)
* ``apiclients.person_auth._throttle``  the per-credential budget is the UTC MINUTE: the call after the budget is refused
  inside the minute and admitted again the instant the next minute starts
* ``event_payouts.annual_review.due``  an open unpaid obligation is due once ``(now - anchor).days >= 365`` ABSOLUTE days
  (the leap scenario's calendar year is 366 days, so a calendar-year rule would disagree); a closed or fully paid one never
* ``machines.service_reports_views._date_range``  decision 627 rule 2: a space's report days are ITS local days. The
  inclusive ``start``/``end`` dates become ``[local midnight of start, local midnight of end + 1)`` as instants, so the
  spring/fall days are 23/25 hours long, not 24. (Fixed in this round: the bounds used the platform zone.)
"""
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

import pytest
from django.conf import settings
from django.utils import timezone

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import mk_world
from tests.census.scenarios_census_D04 import EDGE, key


def freeze(patch, at):
    patch.setattr(timezone, "now", lambda: at)


def clocks(case):
    start, end = case.bounds
    return (start, end - EDGE, end)


def recent_reauth(invoke, case, patch):
    from apps.accounts import reauthentication
    from apps.accounts.reauthentication import RecentAuthenticationRequired
    window = reauthentication.WINDOW
    assert window == timedelta(minutes=10)
    for at in clocks(case):
        freeze(patch, at)
        for stored, fresh in ((at - window, True), (at - window - EDGE, False), (at, True), (at + EDGE, False)):
            patch.setattr(reauthentication, "current", lambda request, stored=stored, **_more: NS(auth_time=stored))
            if fresh:
                assert invoke(NS()).auth_time == stored, (case.name, at, stored)
            else:
                with pytest.raises(RecentAuthenticationRequired):
                    invoke(NS())
        patch.setattr(reauthentication, "current", lambda request, **_more: NS(auth_time=None))
        with pytest.raises(RecentAuthenticationRequired):
            invoke(NS())


def person_throttle(invoke, case, patch):
    from rest_framework.exceptions import Throttled
    budget = 2
    patch.setattr(settings, "PERSON_CREDENTIAL_RATE_PER_MINUTE", budget, raising=False)
    end = case.bounds[1]
    credential = "r9-" + uuid4().hex
    freeze(patch, end - EDGE)
    for _ in range(budget):
        invoke(credential)
    with pytest.raises(Throttled):
        invoke(credential)
    freeze(patch, end)  # the next UTC minute: a fresh budget
    for _ in range(budget):
        invoke(credential)
    with pytest.raises(Throttled):
        invoke(credential)


def annual_due(invoke, case, patch):
    from apps.payments.event_payouts import annual_review

    class History:
        def __init__(self, latest):
            self.latest = latest

        def exclude(self, **values):
            return self

        def order_by(self, *fields):
            return self

        def first(self):
            return self.latest

    year = timedelta(days=365)
    anchor = case.bounds[0]
    paid = {"amount": 0}
    patch.setattr(annual_review, "paid", lambda obligation: paid["amount"])

    def obligation(created, latest=None, state="open"):
        return NS(state=state, approved_minor=100, created_at=created,
                  eligibility_history=History(NS(acknowledged_at=latest) if latest else None))

    for created, latest in ((anchor, None), (anchor - 2 * year, anchor), (anchor, anchor - year)):
        row = obligation(created, latest)
        assert invoke(row, now=anchor + year - EDGE) is False, (case.name, "one microsecond short", latest)
        assert invoke(row, now=anchor + year) is True, (case.name, "exactly 365 days", latest)
        assert invoke(row, now=anchor + year + EDGE) is True, (case.name, "past 365 days", latest)
    assert invoke(obligation(anchor, state="closed"), now=anchor + 2 * year) is False
    paid["amount"] = 100
    assert invoke(obligation(anchor), now=anchor + 2 * year) is False


def report_days(invoke, case, patch):
    world = mk_world(case)
    start, end = case.bounds
    day = case.date.isoformat()
    both = NS(query_params={"start": day, "end": day})
    assert invoke(both, world.space) == (start, end), (case.name, "one local day")
    assert invoke(NS(query_params={"start": day}), world.space) == (start, None)
    assert invoke(NS(query_params={"end": day}), world.space) == (None, end)
    assert invoke(NS(query_params={}), world.space) is None


_TABLE = (
    ("accounts.reauthentication", "require_recent_reauth", recent_reauth, False),
    ("apiclients.person_auth", "_throttle", person_throttle, False),
    ("payments.event_payouts.annual_review", "due", annual_due, False),
)
CASES = {key(module, name): callable_case(key(module, name), exercise) for module, name, exercise, _db in _TABLE}
DATABASE_CASES = {key(module, name) for module, name, _exercise, database in _TABLE if database}

# These functions read no clock any more: they leave the census registry and keep running as ordinary tests
# (test_moved_time_rules_c_census_D04.py). Where each rule is read now is named beside it.
_RANGE = key("operations.views_report_helpers", "_date_range")
MOVED_CASES = {_RANGE: callable_case(_RANGE, report_days)}
MOVED_DATABASE = set(MOVED_CASES)
