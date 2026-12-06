"""Round 14: direct readers (payments gates, public projections, machine resolvers...) read their switch both ways."""
import hashlib

import pytest
from django.db import connection

from apps.makerspaces.models import Makerspace
from tests.census.r14_cases_census_D13 import all_cases, case_keys
from tests.census.read_sites_census_D13 import reader_cycle
from tests.census.switches_census_D13 import upstream_switch, world

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_api_contract]


@pytest.mark.parametrize('name,key', case_keys())
def test_direct_reader_reads_its_switch_both_ways(name, key):
    """The real reader runs for a tenant holding what it needs, on/off/restored, and answers its documented contract."""
    assert connection.get_autocommit()
    case = all_cases()[name]
    capability = key.startswith('feature:')
    slug = 'd13-r14-' + hashlib.sha1(f'{name}|{key}'.encode()).hexdigest()[:12]
    space = world(slug, set(case.modules) | (set() if capability else {key}),
                  features=set(case.features) | ({key.removeprefix('feature:')} if capability else set()))
    Makerspace.objects.filter(pk=space.pk).update(public_site_enabled=True)
    space.refresh_from_db()
    if case.seed:
        case.seed(space)
    on = case.expect(key, True)
    off = on if upstream_switch(key)[0] == 'none' else case.expect(key, False)
    reader_cycle(space, key, lambda: case.call(space, key), expected_on=on, expected_off=off, readers={case.reader})
