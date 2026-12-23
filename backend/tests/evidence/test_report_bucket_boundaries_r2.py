"""Window and watermark edges of the evidence compliance report (line-operations-01-r2 F2).

Decision 2082 routed the report's day through ``report_rollup_zones.local_date``, so ``_live_buckets``
and ``_rolled_buckets`` no longer read a clock and left the D04 time census. Their reviewed boundary
proofs still hold and run here for every D04 scenario. PostgreSQL.
"""
import pytest

from apps.evidence.reports import _live_buckets
from tests.census.round11_r15a_13_census_D04 import live_buckets
from tests.census.round11_r32d_07_census_D04 import rolled
from tests.census.scenarios_census_D04 import SCENARIOS

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda scenario: scenario.name)
def test_live_buckets_count_the_half_open_range(scenario, monkeypatch):
    live_buckets(_live_buckets, scenario, monkeypatch)


@pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda scenario: scenario.name)
def test_rolled_buckets_stop_at_the_watermark_and_range_end(scenario, monkeypatch):
    rolled(scenario, monkeypatch)
