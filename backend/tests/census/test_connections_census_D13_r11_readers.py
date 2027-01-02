"""Round 11: report/dashboard/registry readers read their switch over retained rows (group 2 remainder)."""
import re

import pytest
from django.db import connection

from tests.census.r11_cases_census_D13 import CASES, case_keys
from tests.census.r11_seeds_census_D13 import seed_r11
from tests.census.read_sites_census_D13 import reader_cycle
from tests.census.switches_census_D13 import upstream_switch, world

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_reports]


@pytest.mark.parametrize('name,key', case_keys())
def test_reader_reads_its_switch_both_ways(name, key):
    assert connection.get_autocommit()
    case = CASES[name]
    space = world(re.sub(r'[^a-z0-9]+', '-', 'd13-r11-' + name + '-' + key)[:50],
                  set(case.modules) | ({key} if not key.startswith('feature:') else set()),
                  features=set(case.features))
    for seed in case.seeds:
        seed_r11(space, key, seed)
    on = case.expect(key, True)
    off = on if upstream_switch(key)[0] == 'none' else case.expect(key, False)
    reader_cycle(space, key, lambda: case.call(space, key), expected_on=on, expected_off=off,
                 readers=set(case.readers))
