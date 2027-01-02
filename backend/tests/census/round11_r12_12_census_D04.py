"""Round 12 shard 12 (decisions 832, 898): the platform overview / cross-space counters - one tenant world, stored instants at the scenario day's END.

The counters take ``ids`` (space ids), an optional window and ``now``; each counts rows against the injected clock. Probes at ``end - 1us``, ``end``, ``end + 1us`` (a fresh tenant per check;
``flag``: the tenant's own count is non-zero exactly when the row is counted):

* ``platform_overview_people._lending`` / ``platform_cross_space.metric_counts``  a loan is overdue when ``return_due_at < now`` (strict)
* ``platform_overview_activity._events``  an upcoming event has ``starts_at > now`` (strict); a held one is published and ``ends_at <= now`` (inclusive)
* ``platform_overview_activity._membership``  an active term counts while ``ends_at > now`` (strict)
"""
from datetime import timedelta
from types import SimpleNamespace as NS

from tests.census.round11_r5_world_census_D04 import liveness, make
from tests.census.round11_r8_world_census_D04 import ZERO, loan, term_of_new_member
from tests.census.scenarios_census_D04 import key

HOUR = timedelta(hours=1)
_EVENT_START = make("apps.events.models.Event", "starts_at", status="published", ends_at=lambda t, v: v + HOUR)
_EVENT_END = make("apps.events.models.Event", "ends_at", status="published", starts_at=lambda t, v: v - HOUR)


def _overdue(tenant, value):
    return loan(tenant, value, field="return_due_at")


def _term(tenant, value):
    return term_of_new_member(tenant, value, ends=True)


def _window(at):
    return NS(start=None, end=at + timedelta(days=3650))


def _counted(metric, *, window):
    def call(invoke, tenant, at, row):
        result = invoke([tenant.space.pk], _window(at), at) if window else invoke([tenant.space.pk], now=at)
        return [row.pk] if result[metric].get(tenant.space.pk) else []
    return call


def _both(*adapters):
    def run(scenario, patch):
        for adapter in adapters:
            adapter(scenario, patch)
    return run


_L, _X, _A = "operations.platform_overview_people", "operations.platform_cross_space", "operations.platform_overview_activity"
CASES = {
    key(_L, "_lending"): liveness(key(_L, "_lending"), ((_overdue, "due_lt", ZERO),), _counted("overdue", window=True), flag=True,
                                  scoped=False),
    key(_X, "metric_counts"): liveness(key(_X, "metric_counts"), ((_overdue, "due_lt", ZERO),), _counted("overdue_loans", window=False),
                                       flag=True, scoped=False),
    key(_A, "_events"): _both(
        liveness(key(_A, "_events"), ((_EVENT_START, "live_gt", ZERO),), _counted("events_upcoming", window=True), flag=True, scoped=False),
        liveness(key(_A, "_events"), ((_EVENT_END, "due_lte", ZERO),), _counted("events_held", window=True), flag=True, scoped=False)),
    key(_A, "_membership"): liveness(key(_A, "_membership"), ((_term, "live_gt", ZERO),), _counted("active_terms", window=True),
                                     flag=True, scoped=False),
}
DATABASE_CASES = set(CASES)
