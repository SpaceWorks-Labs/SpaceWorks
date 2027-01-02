"""Actual shared-reader functions, every cross-app registered key, both switch states."""
from importlib import import_module

import pytest
from django.db import connection, transaction
from rest_framework.exceptions import APIException

from tests.census.reader_families_census_D13 import central_cases
from tests.census.read_sites_census_D13 import reader_cycle
from tests.census.switches_census_D13 import world, upstream_switch

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_api_contract]
CASES = central_cases()


@pytest.mark.parametrize('module,function,upstream,mode', CASES,
                         ids=[m + ':' + f + '>' + key for m, f, key, _ in CASES])
def test_generated_shared_reader_contract(module, function, upstream, mode):
    assert connection.get_autocommit(), 'No gate/advisory lock may survive into settings HTTP (613)'
    feature = upstream.removeprefix('feature:')
    is_feature = upstream.startswith('feature:')
    space = world('d13-shared-reader', set() if is_feature else {upstream},
                  features={feature} if is_feature else set())
    reader = getattr(import_module(module), function)
    boolean = mode in {'boolean', 'membership_boolean'}
    expected_on = True if boolean else ({space.pk} if mode == 'ids' else ('allowed', space.pk))
    code = 'capability_disabled' if mode in {'folded', 'any'} else (
        'module_disabled' if mode == 'module_guard' else 'feature_disabled')
    expected_off = False if boolean else (set() if mode == 'ids' else (404, code, feature))
    if upstream_switch(upstream)[0] == 'none':
        expected_off = expected_on  # The decided core contract is an exact uninstall refusal.

    def call():
        space.refresh_from_db()
        argument = feature.removeprefix('membership.') if mode.startswith('membership_') else feature
        target = [space.pk] if mode == 'ids' else space
        if mode == 'any':
            argument = (feature,)
        # Locked guards need a transaction. Exit it BEFORE the next settings
        # request; committed fixture setup and each toggle use autocommit.
        try:
            with transaction.atomic():
                result = reader(target, argument)
            if boolean or mode == 'ids':
                return result
            return ('allowed', result.pk)
        except APIException as exc:
            detail = exc.detail
            key = str(detail.get('feature', detail.get('module', feature)))
            return (exc.status_code, str(detail['code']), key)

    reader_cycle(space, upstream, call, expected_on=expected_on, expected_off=expected_off,
                 readers={(module.replace('.', '/') + '.py', function)})
    assert connection.get_autocommit()
