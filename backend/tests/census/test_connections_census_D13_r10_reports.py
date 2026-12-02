"""Report builders read their module switch over a retained row (round 10, group 2 remainder)."""
import re

import pytest
from django.db import connection

from tests.census.links_census_D13 import gate_sites
from tests.census.read_sites_census_D13 import observed, reader_cycle
from tests.census.report_cases_census_D13 import MASTER_GATED
from tests.census.dashboard_cases_census_D13 import ALL_CASES as CASES, all_case_keys as case_keys, seed_any as seed_row
from tests.census.switches_census_D13 import set_feature, upstream_switch, world

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_reports]


def _space(name, key):
    case = CASES[name]
    space = world(re.sub(r'[^a-z0-9]+', '-', 'd13-r10-' + name + '-' + key)[:50],
                  set(case.modules) | ({key} if not key.startswith('feature:') else set()),
                  features=set(case.features))
    for seed in case.seeds:
        seed_row(space, key, seed)
    return case, space


@pytest.mark.parametrize('name,key', [pair for pair in case_keys() if pair not in MASTER_GATED])
def test_report_builder_reads_its_switch_both_ways(name, key):
    assert connection.get_autocommit()
    case, space = _space(name, key)
    on = case.expect(key, True)
    off = on if upstream_switch(key)[0] == 'none' else case.expect(key, False)
    reader_cycle(space, key, lambda: case.call(space, key), expected_on=on, expected_off=off,
                 readers=set(case.readers))


@pytest.mark.parametrize('name,key', sorted(MASTER_GATED))
def test_master_gated_key_is_decided_before_its_own_read(name, key):
    """The Inventory master gates both the key and the loop around it: on answers via the read, off never reaches it."""
    assert connection.get_autocommit()
    case, space = _space(name, key)
    required = {(path, line) for (_, upstream), rows in gate_sites().items() if upstream == key
                for path, function, line in rows if (path, function) in set(case.readers)}
    assert required
    on = case.expect(key, True)
    for phase in ('on', 'off', 'restored'):
        if phase != 'on':
            set_feature(space, 'loans.enabled', on=phase == 'restored')
        result, executed = observed(lambda: case.call(space, key))
        if phase == 'off':
            assert result == case.expect(key, False)
            assert not required & executed, 'the read was reached although the master gate is off'
        else:
            assert result == on, (phase, result)
            assert required <= executed
            assert {(path, line, key) for path, line in required} <= executed.switches
