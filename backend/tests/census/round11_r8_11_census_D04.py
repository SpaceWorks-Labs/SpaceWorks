"""Round 11 round-8 shard 11 (decision 832): accepted-request pickup expiry (one request and the sweep).

An ACCEPTED request whose ``pickup_until <= now`` is expired (``due_lte``: due AT the instant); one that is still before its
deadline, or that is no longer accepted, is left alone. Both functions MOVE the row (``status`` -> ``expired``), so each probe
clock gets a fresh request and the verdict is that request's own state; ``now`` is passed explicitly and the clock is frozen
to the same instant (``liveness`` probes ``end - 1us`` / ``end`` / ``end + 1us`` of the New York scenario day).
"""
from tests.census.round11_r8_world_census_D04 import ZERO, effect, liveness, loan
from tests.census.scenarios_census_D04 import key


def _accepted(tenant, value):
    return loan(tenant, value, field="pickup_until", status="accepted")


def _issued(tenant, value):
    return loan(tenant, value, field="pickup_until", status="issued")


def _expire_one(invoke, tenant, at, row):
    invoke(row, now=at)


def _expire_due(invoke, tenant, at, row):
    invoke(now=at)


_TABLE = (
    ("expire_request", _expire_one),
    ("expire_due_requests", _expire_due),
)

CASES = {}
for _name, _call in _TABLE:
    _operation = key("hardware_requests.request_lifecycle", _name)
    CASES[_operation] = liveness(
        _operation, ((_accepted, "due_lte", ZERO), (_issued, "never", ZERO)),
        effect(_call, lambda row: row.status == "expired"), scoped=False, per_probe=True)
DATABASE_CASES = set(CASES)
