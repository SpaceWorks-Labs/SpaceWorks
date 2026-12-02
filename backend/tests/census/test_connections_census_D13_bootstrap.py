"""Every exposed feature's actual bootstrap projection disappears and returns."""
from decimal import Decimal

import pytest
from django.db import connection

from apps.makerspaces.platform import bootstrap_payload
from tests.census.reader_families_census_D13 import bootstrap_cases
from tests.census.read_sites_census_D13 import reader_cycle
from tests.census.switches_census_D13 import world

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_api_contract]


@pytest.mark.parametrize('key', bootstrap_cases())
def test_generated_bootstrap_feature_visibility(key):
    assert connection.get_autocommit()
    space = world('d13-bootstrap-feature', set(), features={key})
    if key == 'presence.geofence':
        space.geofence_enabled = True
        space.geofence_latitude, space.geofence_longitude = Decimal('9.931200'), Decimal('76.267300')
        space.save(update_fields=['geofence_enabled', 'geofence_latitude', 'geofence_longitude'])

    def call():
        space.refresh_from_db()
        payload = bootstrap_payload(space)
        visible = key in payload['features']
        if key == 'presence.geofence':
            return (visible, payload['makerspace'].get('geofence_enabled', False))
        return visible

    reader_cycle(space, 'feature:' + key, call,
                 expected_on=(True, True) if key == 'presence.geofence' else True,
                 expected_off=(False, False) if key == 'presence.geofence' else False,
                 readers={('apps/makerspaces/platform.py', 'bootstrap_payload')})
