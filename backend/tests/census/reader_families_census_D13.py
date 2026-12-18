"""Generation contracts for shared readers; no expected value is observed first."""
from apps.makerspaces.capability_definitions import FEATURES, RETIRED_FEATURES
from apps.makerspaces.module_registry import BY_KEY
from tests.census.links_census_D13 import feature_owner_app

# These functions admit any registered feature key, not just the features present
# in a particular tenant. Each generated case supplies the complete prerequisites.
FEATURE_READERS = (
    ('apps.makerspaces.platform', 'feature_enabled', 'boolean'),
    ('apps.makerspaces.guards', 'require_feature', 'guard'),
    ('apps.makerspaces.guards', 'require_feature_locked', 'guard'),
    ('apps.makerspaces.folded_capabilities', 'capability_on', 'boolean'),
    ('apps.makerspaces.folded_capabilities', 'require_capability', 'folded'),
    ('apps.makerspaces.folded_capabilities', 'require_capability_locked', 'folded'),
    ('apps.makerspaces.folded_capabilities', 'require_any_capability', 'any'),
    ('apps.makerspaces.capability_eligibility', 'feature_enabled_servable_ids', 'ids'),
)
MEMBERSHIP_READERS = (
    ('apps.makerspaces.membership_features', 'membership_feature_on', 'membership_boolean'),
    ('apps.makerspaces.membership_features', 'require_membership_feature', 'membership_guard'),
    ('apps.makerspaces.membership_features', 'require_membership_feature_locked', 'membership_guard'),
)


def central_cases():
    cases = []
    for key in sorted(FEATURES.keys() - RETIRED_FEATURES):
        if feature_owner_app(key) == 'makerspaces':
            continue  # This census counts cross-app readers only.
        readers = FEATURE_READERS + (MEMBERSHIP_READERS if key.startswith('membership.') else ())
        cases.extend((module, function, 'feature:' + key, mode) for module, function, mode in readers)
    for key, definition in sorted(BY_KEY.items()):
        if definition.app_label != 'makerspaces':
            cases.extend(('apps.makerspaces.guards', function, key, 'module_guard')
                         for function in ('require_module', 'require_module_locked'))
    return tuple(cases)


def generated_proofs():
    from tests.census.predicate_cases_census_D13 import predicate_cases
    from tests.census.links_census_D13 import gate_sites
    from tests.census.route_readers_census_D13 import route_proofs
    actual = {(p, f, key) for (_, key), rows in gate_sites().items() for p, f, _ in rows}
    cases = {(module.replace('.', '/') + '.py', function, key):
             'tests/census/test_connections_census_D13_shared_readers.py::test_generated_shared_reader_contract'
             for module, function, key, _ in central_cases()}
    cases.update({(spec.path, spec.function, key):
                  'tests/census/test_connections_census_D13_predicates.py::test_generated_policy_predicate_reads_its_switch'
                  for spec, key in predicate_cases()})
    cases.update({('apps/operations/report_sources.py', function, key):
                  'tests/census/test_connections_census_D13_report_readers.py::test_generated_report_source_reader'
                  for function, key in report_cases()})
    from tests.census.report_vocabulary_census_D13 import report_required_features
    cases.update({
        # 1290 sweep: _require_report_sources read added by 05fe8a131; proof at test_connections_census_D13_report_readers.py::test_report_feature_refusal_precedes_local_permission_denial; guard at backend/apps/operations/views_reports.py:76
        ('apps/operations/views_reports.py', '_require_report_sources', 'feature:' + key):
            'tests/census/test_connections_census_D13_report_readers.py::test_report_feature_refusal_precedes_local_permission_denial'
        for key in report_required_features() if key in FEATURES
        and key not in RETIRED_FEATURES and feature_owner_app(key) != 'operations'
    })
    cases.update(route_proofs())
    cases.update({('apps/payments/availability.py', function, key):
                  'tests/census/test_connections_census_D13_money_readers.py::test_generated_money_domain_policy'
                  for function, _, key in money_cases()})
    cases.update({('apps/operations/platform_overview_money.py', 'money_on', key):
                  'tests/census/test_connections_census_D13_overview_money.py::'
                  'test_each_money_overview_operand_independently_controls_visibility'
                  for key in ('feature:charges.enabled', 'feature:finance.donations', 'payments', 'shop')})
    cases.update({('apps/makerspaces/platform.py', 'bootstrap_payload', 'feature:' + key):
                  'tests/census/test_connections_census_D13_bootstrap.py::test_generated_bootstrap_feature_visibility'
                  for key in bootstrap_cases()})
    from tests.census.round4_readers_census_D13 import round4_proofs
    cases.update(round4_proofs())
    from tests.census.round5_readers_census_D13 import round5_proofs
    cases.update(round5_proofs())
    from tests.census.round6_readers_census_D13 import round6_proofs
    cases.update(round6_proofs())
    from tests.census.round8_readers_census_D13 import round8_proofs
    cases.update(round8_proofs())
    from django.conf import settings
    if settings.TOMBSTONED_APPS:
        # Only a tombstoned deployment (the cold-start child boot) prunes the registries, so source reads of
        # a key that no longer exists are never resolved. A full deployment keeps the strict contract below.
        cases = {case: proof for case, proof in cases.items() if case[2] in BY_KEY
                 or (case[2].startswith('feature:') and case[2][len('feature:'):] in FEATURES)}
    assert set(cases) <= actual, ('generation contract has no discovered read', sorted(set(cases) - actual))
    return cases


def report_cases():
    from tests.census.report_vocabulary_census_D13 import report_vocabulary
    modules, features, _ = report_vocabulary()
    upstreams = {key for key in modules if BY_KEY[key].app_label != 'operations'}
    # A tombstoned deployment (the cold-start child boot) prunes the features whose modules are
    # absent from FEATURES; those cases are generated only where the registry still declares them.
    upstreams |= {'feature:' + key for key in features if key in FEATURES
                  and feature_owner_app(key) != 'operations' and key not in RETIRED_FEATURES}
    return tuple((function, key) for function in ('source_enabled', 'require_source') for key in sorted(upstreams))


def money_cases():
    from tests.census.discovery_census_D13 import literal_constant
    from tests.census.links_census_D13 import BACKEND
    domains = literal_constant(BACKEND / 'apps/payments/availability.py', 'CHARGE_DOMAINS')
    cases = []
    for domain in domains:
        cases.extend(('charge_tracking_enabled', domain, key)
                     for key in ('feature:charges.enabled', 'feature:charges.' + domain))
        cases.extend(('online_payments_enabled', domain, key)
                     for key in ('payments', 'feature:payments.enabled', 'feature:payments.' + domain))
    return tuple(cases)


def bootstrap_cases():
    return tuple(key for key, row in sorted(FEATURES.items()) if row.frontend_exposed
                 and key not in RETIRED_FEATURES and feature_owner_app(key) != 'makerspaces')
