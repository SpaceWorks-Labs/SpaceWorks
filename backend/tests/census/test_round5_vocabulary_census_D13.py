"""Round-5 finite producers stay exact and reject unknown caller/registry values."""
import ast
from importlib import import_module

import pytest

from tests.census.reader_keys_census_D13 import BACKEND
from tests.census.round5_vocabulary_census_D13 import return_dictionary, round5_keys, widget_sections

pytestmark = pytest.mark.area_api_contract


def test_report_wrapper_keyword_forwarding_includes_the_live_units_reports():
    from tests.census.report_vocabulary_census_D13 import report_vocabulary
    assert 'membership.units' in report_vocabulary()[1]


@pytest.mark.parametrize('expression,expected', [
    ('"membership.units"', {'required_modules': (), 'required_feature': ('membership.units',)}),
    ('runtime_key', None),
])
def test_forwarded_report_keyword_refuses_unknown_values(monkeypatch, expression, expected):
    from tests.census import forwarded_reports_census_D13 as forwarding
    path = BACKEND / 'apps/operations/report_definitions_example.py'
    source = ('def wrapper(**extra):\n    return ReportDefinition("r", "", (), **extra)\n'
              'wrapper(required_feature=' + expression + ')')
    tree = ast.parse(source)
    owner = tree.body[0]
    call = owner.body[0].value
    monkeypatch.setattr(forwarding, '_sources', lambda: ((path, source),))
    monkeypatch.setattr(forwarding, 'imported_constants', lambda path: {})
    if expected is None:
        with pytest.raises(AssertionError, match='required_feature'):
            forwarding.forwarded_fields(path, owner, call)
    else:
        assert forwarding.forwarded_fields(path, owner, call) == expected


def test_role_feature_dictionary_resolves_the_complete_literal_return_map():
    assert return_dictionary('apps/events/contributions/role_workflow.py', '_feature') == {
        'mentor': 'events.mentoring', 'volunteer': 'events.volunteering'}


def test_dynamic_return_dictionary_is_refused(monkeypatch):
    from tests.census import round5_vocabulary_census_D13 as vocabulary
    monkeypatch.setattr(vocabulary, '_tree', lambda path: ast.parse(
        'def _feature(role):\n    return {"mentor": runtime_key}.get(role)'))
    monkeypatch.setattr(vocabulary, 'imported_constants', lambda path: {})
    with pytest.raises(AssertionError, match='dynamic return map'):
        vocabulary.return_dictionary('apps/events/unknown.py', '_feature')


def test_public_stats_sections_include_appended_widgets_and_the_printing_alias():
    from apps.makerspaces.public_stats_catalogue import WIDGETS
    assert widget_sections() == {row.section for row in WIDGETS.values()}
    assert round5_keys('apps/makerspaces/public_stats_catalogue.py', 'source_available', 'module', 'surface') == {
        'events', 'machines', 'machine_service'}


def test_stock_transfer_form_method_has_a_closed_literal_module_vocabulary():
    assert round5_keys('apps/operations/admin_forms.py',
        'StockTransferAdminForm._require_visible_enabled', 'module', 'module') == {'stock_transfers'}


def test_round4_product_import_failure_is_fixed_at_the_real_urlconf():
    # The round-4 failure was DictField(max_length=500), rejected by DRF at
    # class construction. Import the actual route graph; do not stub the field.
    module = import_module('config.urls')
    assert module.urlpatterns
    from apps.integrations.notification_event_preferences import (
        OperationalNoticeSettingsSerializer, SummaryRecipientsField,
    )
    field = OperationalNoticeSettingsSerializer().fields['space_summaries']
    assert isinstance(field, SummaryRecipientsField)
    assert field.child.max_length == 50


def test_zero_argument_reader_signatures_are_explicit_not_empty():
    from tests.census.build_read_sites_census_D13 import signature
    assert signature('apps/makerspaces/website_visibility.py', 'adapters') == '()'
    assert signature('apps/integrations/notifications_research.py', 'notify_family.build') == '()'
