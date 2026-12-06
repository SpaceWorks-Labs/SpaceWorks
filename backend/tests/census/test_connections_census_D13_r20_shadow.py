"""Round 16: readers whose switch line sits behind their own earlier guard (see `shadow_census_D13`)."""
import hashlib

import pytest
from django.db import connection

from apps.makerspaces.models import Makerspace
from tests.census.r20_shadow_census_D13 import all_pairs, shadow_cases
from tests.census.shadow_census_D13 import shadow_cycle
from tests.census.switches_census_D13 import world

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_api_contract]


@pytest.mark.parametrize('name,key', all_pairs())
def test_shadowed_switch_line_is_read_on_and_refused_by_its_guard_off(name, key):
    """On/restored: the real reader reads this switch on every discovered line. Off: an earlier guard of its own refuses."""
    assert connection.get_autocommit()
    case = shadow_cases()[(name, key)]
    capability = key.startswith('feature:')
    slug = 'd13-r20-' + hashlib.sha1(f'{name}|{key}'.encode()).hexdigest()[:12]
    space = world(slug, set(case.modules) | (set() if capability else {key}),
                  features=set(case.features) | ({key.removeprefix('feature:')} if capability else set()))
    Makerspace.objects.filter(pk=space.pk).update(public_site_enabled=True)
    space.refresh_from_db()
    if case.seed:
        case.seed(space)
    shadow_cycle(space, key, case.call, expected_on=case.expect(key, True), expected_off=case.expect(key, False),
                 readers={case.reader})
