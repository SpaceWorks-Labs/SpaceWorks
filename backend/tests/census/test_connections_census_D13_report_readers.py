"""Report source vocabulary runs the real source predicate and typed guard."""
import pytest
from django.db import connection
from rest_framework.exceptions import APIException

from apps.operations import report_sources
from tests.census.reader_families_census_D13 import report_cases
from tests.census.read_sites_census_D13 import reader_cycle
from tests.census.switches_census_D13 import world, upstream_switch

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_reports]
CASES = report_cases()


@pytest.mark.parametrize('function,upstream', CASES, ids=[f + '>' + key for f, key in CASES])
def test_generated_report_source_reader(function, upstream):
    assert connection.get_autocommit(), 'Report reader fixtures must commit before settings HTTP (613)'
    key = upstream.removeprefix('feature:')
    feature = upstream.startswith('feature:')
    space = world('d13-report-source', set() if feature else {key}, features={key} if feature else set())
    predicate = function == 'source_enabled'
    expected_on = True if predicate else ('allowed', space.pk)
    expected_off = False if predicate else (404, 'capability_disabled' if feature else 'module_disabled')
    if upstream_switch(upstream)[0] == 'none':
        expected_off = expected_on

    def call():
        space.refresh_from_db()
        try:
            result = getattr(report_sources, function)(space, key)
            return result if predicate else ('allowed', result.pk)
        except APIException as exc:
            return (exc.status_code, str(exc.detail['code']))

    reader_cycle(space, upstream, call, expected_on=expected_on, expected_off=expected_off,
                 readers={('apps/operations/report_sources.py', function)})
