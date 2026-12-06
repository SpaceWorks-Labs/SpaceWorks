"""Single-space report/dashboard helpers read their switch (round 9, group 2)."""
import pytest
from django.db import connection

from tests.census.read_sites_census_D13 import reader_cycle
from tests.census.simple_cases_census_D13 import CASES, case_keys
from tests.census.switches_census_D13 import upstream_switch, world
from tests.census.usage_world_census_D13 import seed

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_reports]


@pytest.mark.parametrize('name,key', case_keys())
def test_helper_reads_its_switch_both_ways(name, key):
    assert connection.get_autocommit()
    case = CASES[name]
    space = world(('d13-r9-' + name.replace('_', '-'))[:50], set(case.modules), features=set(case.features))
    if case.seed:
        seed(space, case.seed)
    on = case.expect(key, True)
    off = on if upstream_switch(key)[0] == 'none' else case.expect(key, False)
    reader_cycle(space, key, lambda: case.call(space, key), expected_on=on, expected_off=off, readers={case.reader})
