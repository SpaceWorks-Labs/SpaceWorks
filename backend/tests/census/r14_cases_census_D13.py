"""Round 14 (decision 670, census D13 round 9): the direct-reader family and its registration.

One parametrised proof (`test_direct_reader_reads_its_switch_both_ways`) covers every (reader, key) below. Keys are the
explicit open obligations the gap file listed for each reader; the proofs mapping is built from the same tuples, so a
case can never be cited for a key it does not run.
"""
from importlib import import_module
from pathlib import Path

from tests.census.r14_support_census_D13 import CYCLE


def lane_modules():
    """Per-lane case files `r25_cases_<lane>_census_D13.py` (parallel-safe: a lane only ever writes its own file).

    Each defines `CASES` (same shape as every round file) and optionally `SHADOW_PAIRS`, the (case, key) pairs proved by
    `shadow_cycle` instead of the direct cycle. Names must stay unique across ALL case files (asserted in `raw_cases`)."""
    return [import_module('tests.census.' + path.stem)
            for path in sorted(Path(__file__).parent.glob('r25_cases_*_census_D13.py'))]


def lane_shadow_pairs():
    return tuple(pair for module in lane_modules() for pair in getattr(module, 'SHADOW_PAIRS', ()))


def raw_cases():
    """Every case, deferred pairs included (the shadow family cites some of them)."""
    from tests.census.r14_machines_census_D13 import CASES as machines
    from tests.census.r14_payments_census_D13 import CASES as payments
    from tests.census.r14_spaces_census_D13 import CASES as spaces
    from tests.census.r15_admin_census_D13 import CASES as r15_admin
    from tests.census.r15_machines_census_D13 import CASES as r15_machines
    from tests.census.r15_services_census_D13 import CASES as r15_services
    from tests.census.r16_gates_census_D13 import CASES as r16_gates
    from tests.census.r16_reminders_census_D13 import CASES as r16_reminders
    from tests.census.r16_values_b_census_D13 import CASES as r16_values_b
    from tests.census.r16_values_census_D13 import CASES as r16_values
    from tests.census.r17_events_census_D13 import CASES as r17_events
    from tests.census.r17_loans_census_D13 import CASES as r17_loans
    from tests.census.r17_more_census_D13 import CASES as r17_more
    from tests.census.r17_services_census_D13 import CASES as r17_services
    from tests.census.r18_donations_census_D13 import CASES as r18_donations
    from tests.census.r18_dual_census_D13 import CASES as r18_dual
    from tests.census.r18_extra_census_D13 import CASES as r18_extra
    from tests.census.r18_more_census_D13 import CASES as r18_more
    from tests.census.r18_tail_census_D13 import CASES as r18_tail
    from tests.census.r18_probe_census_D13 import CASES as r18_probe
    from tests.census.r19_close_census_D13 import CASES as r19_close
    from tests.census.r21_cases_census_D13 import CASES as r21
    from tests.census.r22_cases_census_D13 import CASES as r22
    from tests.census.r22b_cases_census_D13 import CASES as r22b
    from tests.census.r23_cases_census_D13 import CASES as r23
    lanes = [module.CASES for module in lane_modules()]
    merged = {}
    for group in (payments, spaces, machines, r15_machines, r15_admin, r15_services, r16_gates, r16_values, r16_values_b, r16_reminders, r17_events, r17_services, r17_loans, r17_more, r18_dual, r18_probe, r18_more, r18_extra, r18_tail, r18_donations, r19_close, r21, r22, r22b, r23, *lanes):
        assert not set(merged) & set(group), set(merged) & set(group)
        merged.update(group)
    return merged


def all_cases():
    merged = raw_cases()
    from dataclasses import replace
    from tests.census.r14_deferred_census_D13 import DEFERRED
    deferred = set(DEFERRED) | set(lane_shadow_pairs())
    kept = {}
    for name, case in merged.items():
        keys = tuple(key for key in case.keys if (name, key) not in deferred)
        if keys:
            kept[name] = case if keys == case.keys else replace(case, keys=keys)
    return kept


def case_keys():
    return tuple((name, key) for name, case in all_cases().items() for key in case.keys)


def r14_proofs():
    from tests.census.r20_shadow_census_D13 import shadow_proofs
    return {**{(*case.reader, key): CYCLE for case in all_cases().values() for key in case.keys}, **shadow_proofs()}
