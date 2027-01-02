"""Each OR operand in the money overview must independently control its result."""
import pytest
from django.db import connection

from apps.operations.platform_overview_money import money_on
from tests.census.read_sites_census_D13 import reader_cycle, observed
from tests.census.switches_census_D13 import world, set_feature

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_payments_ledger]
UPSTREAMS = ('feature:charges.enabled', 'feature:finance.donations', 'payments', 'shop')


@pytest.mark.parametrize('upstream', UPSTREAMS)
def test_each_money_overview_operand_independently_controls_visibility(upstream):
    assert connection.get_autocommit()
    feature = upstream.removeprefix('feature:') if upstream.startswith('feature:') else None
    space = world('d13-overview-money', set() if feature else {upstream}, features={feature} if feature else set())
    # A sibling OR clause must not make a deleted/inverted read pass. Fixture
    # changes also use the real writer and its exact audit assertion.
    for key in ('charges.enabled', 'finance.donations'):
        if key != feature and key in space.enabled_features:
            set_feature(space, key, on=False)

    def call():
        space.refresh_from_db()
        return money_on(space)

    reader_cycle(space, upstream, call, expected_on=True, expected_off=False,
                 readers={('apps/operations/platform_overview_money.py', 'money_on')})


def test_reader_trace_does_not_credit_short_circuited_sibling_keys():
    space = world('d13-trace-short-circuit', {'payments', 'shop'}, features={'charges.enabled', 'finance.donations'})
    result, executed = observed(lambda: money_on(space))
    assert result is True
    reads = {key for path, _, key in executed.switches if path == 'apps/operations/platform_overview_money.py'}
    assert reads == {'feature:charges.enabled'}
    set_feature(space, 'charges.enabled', on=False)
    result, executed = observed(lambda: money_on(space))
    assert result is True
    reads = {key for path, _, key in executed.switches if path == 'apps/operations/platform_overview_money.py'}
    assert reads == {'feature:charges.enabled', 'feature:finance.donations'}
