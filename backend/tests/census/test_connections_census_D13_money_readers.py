"""The finite charge/rail domains read their switches with real saved credentials."""
import pytest
from django.db import connection

from apps.payments.availability import charge_tracking_enabled, online_payments_enabled
from tests.payments.test_models import configured_settings
from tests.census.reader_families_census_D13 import money_cases
from tests.census.read_sites_census_D13 import reader_cycle
from tests.census.switches_census_D13 import world

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_payments_ledger, pytest.mark.area_payments]
CASES = money_cases()


@pytest.mark.parametrize('family,domain,upstream', CASES,
                         ids=[family + ':' + domain + '>' + key for family, domain, key in CASES])
def test_generated_money_domain_policy(family, domain, upstream):
    assert connection.get_autocommit(), 'Money policy switches commit before settings HTTP (613)'
    rail = family == 'online_payments_enabled'
    features = {'charges.enabled', 'charges.' + domain}
    if rail:
        features |= {'payments.enabled', 'payments.' + domain}
    space = world('d13-money-domain', {'payments'} if rail else set(), features=features)
    credentials = configured_settings(space) if rail else None
    reader = online_payments_enabled if rail else charge_tracking_enabled

    def call():
        space.refresh_from_db()
        return reader(space, domain)

    reader_cycle(space, upstream, call, expected_on=True, expected_off=False,
                 readers={('apps/payments/availability.py', family)},
                 retained=() if credentials is None else (type(credentials).objects.filter(pk=credentials.pk),))
