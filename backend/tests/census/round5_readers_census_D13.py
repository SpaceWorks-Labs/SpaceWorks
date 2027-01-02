"""Cold-start availability readers and the audited tenant module-status projection."""
from tests.census.round4_readers_census_D13 import family_cases

DEPLOYMENT_READERS = (
    ('apps/makerspaces/platform.py', 'available_modules'),
    ('apps/makerspaces/guards.py', 'require_module_for_servable'),
    ('apps/makerspaces/module_install.py', 'module_status'),
    ('apps/makerspaces/module_install.py', 'install_module'),
    ('apps/makerspaces/module_install.py', '_apply'),
    ('apps/makerspaces/scheduled_scope.py', 'source_configured'),
    ('apps/operations/report_coverage.py', 'check_report_module_coverage'),
)


def round5_proofs():
    return {case: 'tests/census/test_connections_census_D13_deployment_readers.py::'
                  'test_cold_start_availability_readers_keep_tenant_configuration'
            for case in family_cases(DEPLOYMENT_READERS, features=False)}
