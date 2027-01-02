"""All modules in real overview/health readers, with audited tenant-off restoration."""
import pytest
from django.db import connection

from apps.makerspaces.module_registry import BY_KEY
from config.locale_resolution import display
from tests.census.round4_readers_census_D13 import MATRIX_READERS, family_cases
from tests.census.read_sites_census_D13 import reader_cycle
from tests.census.switches_census_D13 import world, upstream_switch

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_reports]
CASES = family_cases(MATRIX_READERS, features=False)


@pytest.mark.parametrize('path,function,upstream', CASES,
                         ids=[f + '>' + key for _, f, key in CASES])
def test_every_module_in_the_actual_matrix_and_health_report(path, function, upstream):
    assert connection.get_autocommit() and not connection.in_atomic_block
    space = world('d13-module-projections', {upstream, 'reports'})

    def expected(on):
        if function == 'module_matrix':
            return {'key': upstream, 'label': display(BY_KEY[upstream].label),
                    'on_in': int(on), 'off_in': int(not on), 'space_ids': [space.pk] if on else []}
        from apps.operations.report_coverage import REPORT_MODULE_COVERAGE
        return {'module_key': upstream, 'enabled': on, 'runtime_available': True,
                'coverage_kind': REPORT_MODULE_COVERAGE[upstream].kind,
                'activity_count': 0, 'failure_count': 0, 'last_activity_at': None,
                'rollup_watermark': None, 'rollup_state': 'not_started'}

    def call():
        space.refresh_from_db()
        if function == 'module_matrix':
            from apps.operations.platform_overview_ops import module_matrix
            rows = module_matrix([space])
            return next(row for row in rows if row['key'] == upstream)
        from apps.operations.reports_module_health import build_module_operational_health
        result = build_module_operational_health(space.pk)
        rows = [row for row in result.records if row['module_key'] == upstream]
        assert len(rows) == 1
        return rows[0]

    reader_cycle(space, upstream, call, expected_on=expected(True),
                 expected_off=expected(upstream_switch(upstream)[0] == 'none'), readers={(path, function)})
