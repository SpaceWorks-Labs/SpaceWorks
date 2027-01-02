"""Direct reader families whose fixtures have independent, exact policy outcomes."""
from tests.census.links_census_D13 import gate_sites

REPORT_READERS = (
    ('apps/operations/report_sources.py', 'definition_live'),
    ('apps/operations/report_subjects.py', 'authorize'),
    ('apps/operations/report_schedule_services.py', '_source_skip_reason'),
)
MATRIX_READERS = (
    ('apps/operations/platform_overview_ops.py', 'module_matrix'),
    ('apps/operations/reports_module_health.py', 'build_module_operational_health'),
)
MEMBER_READERS = (
    ('apps/admin_api/views_membership_l4_common.py', 'staff_space'),
    ('apps/admin_api/views_membership_l4_common.py', 'staff_membership'),
)
PROJECTION_READERS = (
    ('apps/makerspaces/scheduled_scope.py', 'source_configured'),
    ('apps/events/serializers_event_details.py', 'EventAdminSerializer._feature_enabled'),
)


def family_cases(readers, *, features):
    return tuple(sorted({(path, function, key) for (_, key), rows in gate_sites().items()
                         for path, function, _ in rows if (path, function) in readers
                         and key.startswith('feature:') == features}))


def round4_proofs():
    proofs = {}
    for readers, features, suffix, function in (
        (REPORT_READERS, True, 'report_policies', 'test_report_definition_policy_reader'),
        (MATRIX_READERS, False, 'module_matrix', 'test_every_module_in_the_actual_matrix_and_health_report'),
        (MEMBER_READERS, True, 'member_lookups', 'test_scoped_membership_lookup_reads_its_feature'),
        (MEMBER_READERS, False, 'member_lookups', 'test_scoped_membership_lookup_reads_its_feature'),
        (PROJECTION_READERS, True, 'feature_projections', 'test_scheduled_source_and_event_flags_read_live_features'),
    ):
        proofs.update({case: f'tests/census/test_connections_census_D13_{suffix}.py::{function}'
                       for case in family_cases(readers, features=features)})
    return proofs
