"""The notification-family switch reader, run for real on/off/restored for every key it can read (round 13)."""
import pytest
from django.db import connection

from apps.integrations.recipients_selection import feature_available
from tests.census.r13_cases_census_D13 import READER, read_keys, sources, upstream_part
from tests.census.read_sites_census_D13 import reader_cycle
from tests.census.switches_census_D13 import set_feature, upstream_switch, world

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_api_contract]


@pytest.mark.parametrize('upstream', read_keys())
def test_feature_available_reads_its_switch_both_ways(upstream):
    """The family (or source kind) that maps to `upstream` is on while its switch is, off when it is flipped.

    For an any-of string the sibling capability is switched off first, so this key's own operand decides."""
    assert connection.get_autocommit()
    part = upstream_part(upstream)
    family, source_kind, value = sources()[part]
    capability = upstream.startswith('feature:')
    space = world(('d13-r13-' + part.replace('.', '-').replace('_', '-'))[:50],
                  set() if capability else {part}, features={part} if capability else ())
    for other in value.split('|'):
        space.refresh_from_db()
        if other != part and '.' in other and other in (space.enabled_features or []):  # an unset sibling is already off
            set_feature(space, other, on=False)
    core = upstream_switch(upstream)[0] == 'none'

    def call():
        space.refresh_from_db()
        return feature_available(space, family, source_kind=source_kind)

    reader_cycle(space, upstream, call, expected_on=True, expected_off=True if core else False, readers={READER})
