"""Finite producer regressions and exact joins; these tests require no DB."""
import pytest

from tests.census.round4_vocabulary_census_D13 import dictionary_column, method_keys, constructor_field

pytestmark = pytest.mark.area_api_contract


def test_form_provider_switch_column_survives_model_and_nullable_selector_columns():
    assert dictionary_column('apps/events/contracts/form_registration.py', 'FORMS', 3) == {
        'events.hackathons', 'events.volunteering', 'events.mentoring', 'events.mentor_rounds'}


def test_readiness_switch_column_survives_nullable_permission_columns():
    assert dictionary_column('apps/events/programme/readiness.py', 'EXPECTED_SUMMARIES', 3) == {
        'events.hackathons', 'events.mentoring', 'events.volunteering', 'events.certificate_designer'}


def test_serializer_method_vocabulary_includes_comprehension_and_literal_calls():
    assert method_keys('apps/events/serializers_event_details.py', '_feature_enabled', 1) == {
        'events.invites', 'events.ticket_types', 'events.promo_codes', 'events.organization_audience',
        'events.certificate_designer', 'events.website', 'events.embed', 'events.online_delivery',
        'events.short_links', 'events.orders', 'events.addons', 'events.transfers', 'events.desk_collect',
        'events.refund_override', 'events.venue_fees', 'events.series_passes', 'events.broadcasts',
        'events.offline_checkin', 'reports.event_exports', 'reports.event_pdf'}


def test_website_module_vocabulary_is_exactly_the_registered_domain_pair():
    assert constructor_field('WebsiteAdapter', 'module', 1) == {'events', 'bookings'}
    from apps.makerspaces.website_visibility import _adapters
    assert {row.module for row in _adapters.values()} == constructor_field('WebsiteAdapter', 'module', 1)


def test_round4_proofs_point_to_readers_with_an_authored_runtime_case():
    from tests.census.round4_readers_census_D13 import round4_proofs
    proofs = round4_proofs()
    assert proofs
    assert {path for path, _, _ in proofs} == {
        'apps/operations/report_sources.py', 'apps/operations/report_subjects.py',
        'apps/operations/report_schedule_services.py', 'apps/operations/platform_overview_ops.py',
        'apps/operations/reports_module_health.py', 'apps/admin_api/views_membership_l4_common.py',
        'apps/makerspaces/scheduled_scope.py', 'apps/events/serializers_event_details.py'}


def test_method_vocabulary_refuses_a_new_runtime_argument(monkeypatch):
    import ast
    from tests.census import round4_vocabulary_census_D13 as vocabulary
    source = 'def project(self, value):\n    self._feature_enabled(obj, value)'
    monkeypatch.setattr(vocabulary, '_tree', lambda path: ast.parse(source))
    monkeypatch.setattr(vocabulary, 'imported_constants', lambda path: {})
    assert vocabulary.method_keys('apps/events/reader.py', '_feature_enabled', 1) is None


def test_column_vocabulary_refuses_an_unknown_value(monkeypatch):
    import ast
    from tests.census import round4_vocabulary_census_D13 as vocabulary
    source = 'FORMS = {"new": (Model, "field", None, runtime_key)}'
    monkeypatch.setattr(vocabulary, '_tree', lambda path: ast.parse(source))
    monkeypatch.setattr(vocabulary, 'imported_constants', lambda path: {})
    with pytest.raises(AssertionError, match='runtime_key'):
        vocabulary.dictionary_column('apps/events/provider.py', 'FORMS', 3)


def test_readiness_producer_summary_matches_the_complete_registered_vocabulary():
    from apps.events.programme.providers import readiness_providers
    assert {provider.feature for provider in readiness_providers()} == dictionary_column(
        'apps/events/programme/readiness.py', 'EXPECTED_SUMMARIES', 3)


def test_nullable_caller_keeps_the_real_nonnull_default():
    from tests.census.caller_keys_census_D13 import call_keys
    source = 'from apps.payments.l5_gates import finance_space\nfinance_space(actor, pk)\nfinance_space(actor, pk, None)'
    assert call_keys(source, 'apps.payments.reader', ('apps.payments.l5_gates', 'finance_space'),
                     2, 'feature', default='finance.ledger', allow_none=True) == ({'finance.ledger'}, ())


def test_method_parameter_shadows_an_imported_finite_registry(monkeypatch):
    import ast
    from tests.census import round4_vocabulary_census_D13 as vocabulary
    source = ('def project(self, KEYS):\n    for key in KEYS:\n'
              '        self._feature_enabled(obj, key)')
    monkeypatch.setattr(vocabulary, '_tree', lambda path: ast.parse(source))
    monkeypatch.setattr(vocabulary, 'imported_constants', lambda path: {'KEYS': ('reports.event_pdf',)})
    assert vocabulary.method_keys('apps/events/reader.py', '_feature_enabled', 1) is None
