"""Case registration, exact defect marks, and frozen missing-proof inventory.

Missing proofs and unreviewed calendar sites are ordinary failures. Only
confirmed product defects may use xfail; the universal guard stays strict until
every gap is replaced by an executable case or a justified applicability reason.
"""
from collections import Counter
from importlib import import_module
from pathlib import Path

from tests.census.calendar_cases_census_D04 import CASES as CALENDAR
from tests.census.deadline_cases_census_D04 import CASES as DEADLINES
from tests.census.adapters.d04_buckets import derive_remote_bucket
from tests.census.adapters.d04_calendar import derive
from tests.census.exemptions_census_D04 import DERIVED_REVERIFICATIONS
from tests.census.exemptions_census_D04 import EXEMPTIONS as REVIEWED_EXEMPTIONS
from tests.census.inventory_census_D04 import census
from tests.census.projection_cases_census_D04 import CASES as PROJECTIONS
from tests.census.quota_cases_census_D04 import CASES as QUOTAS
from tests.census.renewal_cases_census_D04 import CASES as RENEWALS
from tests.census.round2_cases_census_D04 import CASES as ROUND2
from tests.census.round3_cases_census_D04 import CASES as ROUND3
from tests.census.round4_scalar_census_D04 import CASES as ROUND4_SCALAR
from tests.census.round4_lookup_census_D04 import CASES as ROUND4_LOOKUP
from tests.census.round5_scalar_census_D04 import CASES as ROUND5_SCALAR
from tests.census.round5_lookup_census_D04 import CASES as ROUND5_LOOKUP
from tests.census.round6_627_census_D04 import CASES as ROUND6_627, DEFECTS as ROUND6_627_DEFECTS
from tests.census.round6_calendar_census_D04 import CASES as ROUND6_CALENDAR
from tests.census.round6_expiry_census_D04 import CASES as ROUND6_EXPIRY
from tests.census.round7_days_census_D04 import CASES as ROUND7_DAYS
from tests.census.round7_windows_census_D04 import CASES as ROUND7_WINDOWS
from tests.census.round8_defects_census_D04 import CASES as ROUND8_DEFECTS
from tests.census.round8_reports_census_D04 import CASES as ROUND8_REPORTS
from tests.census.round9_trend_census_D04 import CASES as ROUND9_TREND
from tests.census.round10_expiry_census_D04 import CASES as ROUND10_EXPIRY
from tests.census.scenarios_census_D04 import key
from tests.census.adapters.d04_claims import CASES as CLAIM_CASES
from tests.census.adapters.d04_family import derive_family
from tests.census.adapters.d04_sweep import sweep_cases
from tests.census.adapters.d04_recordonly import derive_inert

def _parallel_groups(attribute):
    """Decision 759: parallel census lanes drop `round11_<lane>_NN_census_D04.py` shards exporting CASES (and optionally
    DATABASE_CASES); each shard is one group, so a duplicate key across shards still fails the length assertion below."""
    groups = []
    for path in sorted(Path(__file__).parent.glob("round11_*_census_D04.py")):
        values = getattr(import_module("tests.census." + path.stem), attribute, None)
        if values:
            groups.append(values)
    return tuple(groups)


CASE_GROUPS = (CALENDAR, DEADLINES, PROJECTIONS, QUOTAS, RENEWALS, ROUND2, ROUND3,
               ROUND4_SCALAR, ROUND4_LOOKUP, ROUND5_SCALAR, ROUND5_LOOKUP, ROUND6_EXPIRY, ROUND6_CALENDAR, ROUND6_627, ROUND7_WINDOWS, ROUND7_DAYS, ROUND8_DEFECTS, ROUND8_REPORTS, ROUND9_TREND, ROUND10_EXPIRY,
               *_parallel_groups("CASES"))
STATIC_CASES = {operation: adapter for group in CASE_GROUPS for operation, adapter in group.items()}
_DUPLICATES = sorted(operation for operation, count in Counter(op for group in CASE_GROUPS for op in group).items() if count > 1)
assert len(STATIC_CASES) == sum(map(len, CASE_GROUPS)), f"operation keys registered by more than one case group: {_DUPLICATES}"

def load_dicts(pattern, attribute):
    result = {}
    for path in sorted(Path(__file__).parent.glob(pattern)):
        values = getattr(import_module("tests.census." + path.stem), attribute)
        assert not result.keys() & values.keys(), path
        result.update(values)
    return result


def all_gap_rows():
    """Every reviewed gap row, including those a generated family proof currently credits."""
    return load_dicts("gaps_*_census_D04.py", "GAPS")


# Round 8 (CENSUS-CLOSE): exemptions whose premise is RE-VERIFIED from the current source on every
# collection (adapters/d04_recordonly.py). A body edit that breaks the premise drops the row back to a gap.
BEHAVIOR_EXEMPTIONS = {
    key: (fingerprint, f"{reason}; re-verified 1290 sweep at {DERIVED_REVERIFICATIONS[key]}"
          if key in DERIVED_REVERIFICATIONS else reason)
    for key, (fingerprint, reason) in derive_inert(census()[0]).items()
    if key not in STATIC_CASES
}
BEHAVIOR_EXEMPTIONS.update(REVIEWED_EXEMPTIONS)

# Round 3 (wave 630): persisted worlds plus generated family proofs, re-derived on every collection.
# A derived operation that stops matching simply leaves CASES and reappears as a gap row.
SWEEP_CASES = sweep_cases()
DIRECT_CASES = {**CLAIM_CASES, **SWEEP_CASES}
# claim_reminders refuses an outer transaction (autocommit). Decision 759 hook (round 25): a round11 shard may also export
# TRANSACTIONAL_CASES, the keys of ITS CASES whose adapter needs autocommit (mandatory-encrypted rows: prepare_tenant_key refuses any
# atomic block); they get django_db(transaction=True) exactly like CLAIM_CASES and must not also be listed in DATABASE_CASES.
TRANSACTIONAL = frozenset(CLAIM_CASES).union(*_parallel_groups("TRANSACTIONAL_CASES"))
DERIVED = derive_family({operation.key for operation in census()[0]},
                        set(STATIC_CASES) | set(BEHAVIOR_EXEMPTIONS), DIRECT_CASES,
                        static_cases=set(STATIC_CASES),
                        non_temporal=set(BEHAVIOR_EXEMPTIONS) - set(all_gap_rows()))
CASES = {**STATIC_CASES, **DERIVED}

# Only individually reviewed non-temporal scanner false positives are exempt.
# Recording a timestamp alone never discharges scheduling/deadline side effects.

# Decision 627: the three source-observed violations that have an executable witness (strict xfail).
BEHAVIOR_DEFECTS = dict(ROUND6_627_DEFECTS)


def proof_gaps():
    # A row proven by a registered case (static shard or derived family) is no longer a gap; its fingerprint stays in
    # ``reviewed_operations`` through ``all_gap_rows``, so a body edit still fails the inventory test.
    return {key: row for key, row in all_gap_rows().items()
            if key not in CASES and key not in BEHAVIOR_EXEMPTIONS}


def derived_exemptions():
    """Calendar sites whose OWN current source proves a canonical pattern (adapters/d04_calendar.py).

    Re-derived on every run: a code change that stops matching drops the site out of this set, so it
    shows up as an unknown/unreviewed site instead of inheriting an old review.
    """
    return {site.key: (site.fingerprint, reason)
            for site in census()[1]
            if (found := derive(site) or derive_remote_bucket(site)) is not None for reason in [found[1]]}


def static_exemptions():
    # Hand-reviewed rows win; derived rows only cover what no reviewer has recorded.
    return {**derived_exemptions(), **load_dicts("policy_*_census_D04.py", "EXEMPTIONS")}


def static_gaps():
    # A site a premise now proves (re-derived every run) is no longer an open review.
    derived = derived_exemptions()
    return {key: row for key, row in load_dicts("policy_*_census_D04.py", "GAPS").items() if key not in derived}


def static_defects():
    return load_dicts("policy_*_census_D04.py", "DEFECTS")


def reviewed_operations():
    return {**{key: record[0] for key, record in all_gap_rows().items()},
            **load_dicts("operations_*_census_D04.py", "OPERATIONS")}
