"""Round 15 lane B shard 11 (decisions 760, 898): the payment sweeps' own clock handling over a persisted tenant (the per-row workers are stand-ins that record what they are given).

* ``payments.refund_case_sweeper.rebuild_missed_refund_cases``  the sweep looks back exactly ``LOOKBACK`` = 7 ELAPSED days from its ``now`` (decision 898) but never before the deploy watermark
  (``max(now - 7 d, watermark)``, inclusive both ways); with no watermark it does nothing. The task and its Beat entry are credited through it (the task is a thin forwarder)
* ``payments.gateway_poll.run_gateway_poll``  ONE instant per sweep: the explicit ``now`` (or the clock read once) is what every checkout and refund poll receives
  (task and Beat credited the same way)
"""
from datetime import timedelta
from types import SimpleNamespace as NS

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import mk_world
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

WEEK = timedelta(days=7)


def _rebuild(operation):
    def exercise(invoke, case, patch):
        from apps.payments import refund_case_sweeper as module
        mk_world(case)
        now, seen = case.now, []
        patch.setattr(module, "missed_registration_cases", lambda space, since, limit: seen.append(since) or [])
        patch.setattr(module, "missed_membership_cases", lambda space, since, limit: seen.append(since) or [])
        for watermark, expected in ((now - WEEK - 24 * 3600 * timedelta(seconds=1), now - WEEK), (now - WEEK - EDGE, now - WEEK),
                                    (now - WEEK, now - WEEK), (now - WEEK + EDGE, now - WEEK + EDGE), (now - EDGE, now - EDGE)):
            seen.clear()
            patch.setattr(module, "deploy_watermark", lambda _w=watermark: _w)
            invoke(now=now)
            assert seen and set(seen) == {expected}, (watermark, set(seen))
        seen.clear()
        patch.setattr(module, "deploy_watermark", lambda: None)
        assert invoke(now=now) == {"opened": 0, "skipped": 0, "failed": 0, "released": 0} and seen == []
    return callable_case(operation, exercise)


def _poll(operation):
    def exercise(invoke, case, patch):
        from apps.payments import gateway_poll as module
        mk_world(case)
        seen = []
        patch.setattr(module, "_open_attempts", lambda space: [NS(pk=1)])
        patch.setattr(module, "_pending_refunds", lambda space, now: seen.append(now) or [NS(pk=2)])
        patch.setattr(module, "_poll_attempt", lambda row, now: seen.append(now) or True)
        patch.setattr(module, "_poll_refund", lambda row, now: seen.append(now) or True)
        counts = invoke(now=case.now)
        assert seen and set(seen) == {case.now} and counts["checkouts"] >= 1 and counts["refunds"] >= 1, (counts, set(seen))
        seen.clear()
        freeze(patch, case.now + EDGE)
        invoke()
        assert seen and set(seen) == {case.now + EDGE}
    return callable_case(operation, exercise)


_S, _G = "payments.refund_case_sweeper", "payments.gateway_poll"
CASES = {
    key(_S, "rebuild_missed_refund_cases"): _rebuild(key(_S, "rebuild_missed_refund_cases")),
    key(_G, "run_gateway_poll"): _poll(key(_G, "run_gateway_poll")),
}
DATABASE_CASES = set(CASES)
