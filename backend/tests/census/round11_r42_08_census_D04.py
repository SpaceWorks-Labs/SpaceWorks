"""Round 42 shard 08: a hosting refund that was made can still fail; it is read again for 45 days."""
from datetime import timedelta

from tests.census.round11_r40a_00_census_D04 import STEPS, case_of, freeze


def late_failure(invoke, case, patch):
    freeze(case, patch)
    for step, watched in zip(STEPS, (False, True, True)):
        item = {"refunded": True, "refunded_at": case.now - timedelta(days=45) + step}
        assert invoke(item) is watched, (case.name, step)
    assert invoke({"refunded": False, "refunded_at": case.now}) is False, case.name


CASES = dict((case_of("managed_hosting.extra_payments", "_recently_made", late_failure),))
