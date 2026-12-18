"""Round 12 shard 11 (decisions 832, 898): pricing windows - member terms, discount validity and elapsed-time quantities.

Stored-instant ``liveness`` rows on the New York scenario day's END (fresh tenant per check; probes at ``end - 1us``, ``end``, ``end + 1us``):

* ``discounts.member_plan_ids``  a plan counts while ``term.starts_at <= now`` (inclusive) and ``term.ends_at > now`` (strict)
* ``discounts.candidates``  a rule applies while ``starts_at <= now`` (inclusive) and ``ends_at > now`` (strict)

Pure quantity builders (no database), asserted on the five scenarios with ELAPSED seconds, so a 23-hour or 25-hour DST day is priced as exactly that many hours:

* ``build_loans.late_lines``  days late = LOCAL wall-clock days past ``due`` plus ``grace`` local days (decision 1042): nothing late AT the deadline, 1 day one microsecond later, still 1 at 24 h, 2 after it
* ``build_other.booking_lines``  hourly quantity is the elapsed minutes of the booking, so local midnight to the next local midnight bills 23 / 24 / 25 hours
"""
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace as NS

from apps.makerspaces.local_time import add_local_days
from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r5_world_census_D04 import liveness, make
from tests.census.round11_r8_world_census_D04 import ZERO, term_of_new_member
from tests.census.scenarios_census_D04 import EDGE, key

_T = lambda ends: (lambda tenant, value: term_of_new_member(tenant, value, ends=ends))  # noqa: E731
_RULE_ENDS = make("apps.payments.models_pricing_rules.PriceDiscount", "ends_at", audience="all_members", is_active=True, percent_bps=1000,
                  starts_at=lambda tenant, value: None)
_RULE_STARTS = make("apps.payments.models_pricing_rules.PriceDiscount", "starts_at", audience="all_members", is_active=True, percent_bps=1000,
                    ends_at=lambda tenant, value: None)


def _plans(invoke, tenant, at, row):
    return [row.pk] if invoke(tenant.space, row.borrower, at) else []


def _rules(invoke, tenant, at, row):
    return invoke(tenant.space, "bookings", tenant.member, now=at, audiences=["all_members"])


def _both(*adapters):
    def run(scenario, patch):
        for adapter in adapters:
            adapter(scenario, patch)
    return run


def late(invoke, case, patch):
    card = NS(makerspace=NS(timezone="America/New_York"), currency="USD", prefetch=lambda *args: None, default=lambda name: NS(amount=Decimal("1"), grace=1, source="default", cap=None),
              resolve=lambda name, targets: NS(amount=Decimal("1"), source="default", cap=None))
    due = case.bounds[0]
    deadline = add_local_days(card.makerspace, due, 1)  # one grace day, LOCAL (decision 1042)
    full_day = add_local_days(card.makerspace, deadline, 1) - deadline  # 23 / 24 / 25 elapsed hours
    for shift, days in ((timedelta(0), None), (EDGE, 1), (full_day, 1), (full_day + EDGE, 2)):
        found = invoke(card, [(NS(pk=1), 1)], due_at=due, now=deadline + shift)
        assert (found[0].quantity if found else None) == (Decimal(days) if days else None), (case.name, shift)


def booking(invoke, case, patch):
    start, end = case.bounds
    hourly = NS(amount=Decimal("10"), increment=1, cap=None, source="item")
    card = NS(currency="USD", resolve=lambda name, targets, legacy_item=None: hourly if name == "per_hour" else NS(amount=Decimal("0")))
    space = NS(pk=1, name="Room", payment_amount=0)
    found = invoke(card, space, starts_at=start, ends_at=end)
    assert found[0].quantity == Decimal((end - start).total_seconds() / 3600), case.name


_P, _L, _O = "payments.pricing.discounts", "payments.pricing.build_loans", "payments.pricing.build_other"
CASES = {
    key(_P, "member_plan_ids"): _both(
        liveness(key(_P, "member_plan_ids"), ((_T(True), "live_gt", ZERO),), _plans, flag=True, scoped=False),
        liveness(key(_P, "member_plan_ids"), ((_T(False), "due_lte", ZERO),), _plans, flag=True, scoped=False)),
    key(_P, "candidates"): _both(
        liveness(key(_P, "candidates"), ((_RULE_ENDS, "live_gt", ZERO),), _rules),
        liveness(key(_P, "candidates"), ((_RULE_STARTS, "due_lte", ZERO),), _rules)),
    key(_L, "late_lines"): callable_case(key(_L, "late_lines"), late),
    key(_O, "booking_lines"): callable_case(key(_O, "booking_lines"), booking),
}
DATABASE_CASES = {key(_P, "member_plan_ids"), key(_P, "candidates")}
