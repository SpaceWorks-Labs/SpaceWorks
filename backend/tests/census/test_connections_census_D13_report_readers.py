"""Report source vocabulary runs the real source predicate and typed guard."""
import pytest
from django.db import connection
from django.urls import reverse
from rest_framework.exceptions import APIException

from apps.operations import report_sources
from apps.operations.report_registry import REPORT_REGISTRY
from tests.census.links_census_D13 import source_reads
from tests.census.reader_families_census_D13 import report_cases
from tests.census.read_sites_census_D13 import observed, reader_cycle
from tests.census.report_vocabulary_census_D13 import report_required_features
from tests.census.switches_census_D13 import set_feature, world, upstream_switch
from tests.return_helpers import make_member
from tests.stage4.helpers import bearer_client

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


def test_required_report_feature_vocabulary_matches_the_live_registry():
    assert report_required_features() == {d.required_feature for d in REPORT_REGISTRY.values() if d.required_feature}


@pytest.mark.parametrize('feature', sorted(report_required_features()))
def test_report_feature_refusal_precedes_local_permission_denial(feature):
    assert connection.get_autocommit()
    definition = min((d for d in REPORT_REGISTRY.values() if d.required_feature == feature), key=lambda d: d.key)
    sources = {part for source in definition.required_modules for part in source.split('|')}
    space = world('d13-report-precedence', {'reports'} | {part for part in sources if '.' not in part},
                  features={feature} | {part for part in sources if '.' in part})
    client = bearer_client(make_member('d13-report-handover', space, membership_role='handover'))
    url = reverse('analytics-generic', args=[space.pk, definition.key])
    path = 'apps/operations/views_reports.py'
    (line,) = [line for p, function, line, kind, key in source_reads()[0]
               if (p, function, kind, key) == (path, '_require_report_sources', 'feature', feature)]
    enabled = {'detail': 'You do not have permission to perform this action.', 'code': 'permission_denied'}
    disabled = {'detail': f'{feature} is turned off for this makerspace.',
                'code': 'feature_disabled', 'feature': feature}

    # Handover has local staff standing and the report action is refused. The live
    # source guard decides whether the response is that refusal or the feature 404.
    for phase, status, expected in (('on', 403, enabled), ('off', 404, disabled), ('restored', 403, enabled)):
        if phase != 'on':
            set_feature(space, feature, on=phase == 'restored')
        response, executed = observed(lambda: client.get(url))
        body = response.json()
        assert (response.status_code, body['code'], body) == (status, expected['code'], expected)
        assert (path, line, 'feature:' + feature) in executed.switches
