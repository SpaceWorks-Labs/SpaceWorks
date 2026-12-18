"""Discovery contracts for finite computations, wrappers and source registries."""
import ast

import pytest

from tests.census.discovery_census_D13 import reads
from tests.census.finite_keys_census_D13 import literal

pytestmark = pytest.mark.area_api_contract


def test_positive_branch_constraints_resolve_keywords_without_leaking_to_the_else():
    source = ('def run(space, channel):\n'
              '    if channel in {"sms", "whatsapp"}:\n'
              '        module_enabled(space, module_key=channel)\n'
              '    else:\n        module_enabled(space, channel)')
    assert [(kind, key) for _, _, kind, key, _ in reads(source)] == [
        ('module', 'sms'), ('module', 'whatsapp'), ('module', None)]


def test_right_hand_boolean_gate_inherits_only_the_proved_left_constraint():
    source = 'channel in ("sms", "whatsapp") and module_enabled(space, channel)'
    assert [key for _, _, _, key, _ in reads(source)] == ['sms', 'whatsapp']


@pytest.mark.parametrize('source,expected', [
    ('KEYS = {"mentor": "events.mentoring", "volunteer": "events.volunteering"}\n'
     'feature_enabled(space, KEYS[role])', ('events.mentoring', 'events.volunteering')),
    ('KEYS = {"mentor": "events.mentoring", "volunteer": "events.volunteering"}\n'
     'feature_enabled(space, KEYS["mentor"])', ('events.mentoring',)),
    ('for domain in ("events", "bookings"):\n    feature_enabled(space, f"charges.{domain}")',
     ('charges.events', 'charges.bookings')),
    ('KEYS = {"mentor": "events.mentoring", "volunteer": "events.volunteering"}\n'
     'for role, key in KEYS.items():\n    feature_enabled(space, key=key)',
     ('events.mentoring', 'events.volunteering')),
    ('for title, key in ((translate("E"), "events.orders"), (translate("B"), "bookings.exports")):\n'
     '    feature_enabled(space, key)', ('events.orders', 'bookings.exports')),
    ('key = {"a": "events.orders", "b": "bookings.exports"}.get(chosen)\n'
     'if key and feature_enabled(space, key):\n    pass', ('events.orders', 'bookings.exports')),
])
def test_finite_switch_expressions_enumerate_every_declared_key(source, expected):
    assert tuple(key for _, _, _, key, _ in reads(source)) == expected


@pytest.mark.parametrize('expression', [
    'KEYS[chosen]', 'f"events.{chosen}"', 'KEYS.get(chosen, runtime_default)',
])
def test_unknown_registry_or_fallback_is_not_silently_discarded(expression):
    bindings = {'KEYS': {'one': 'events.orders'}} if '.get' in expression else {}
    assert literal(ast.parse(expression, mode='eval').body, bindings) is None


def test_dictionary_expansion_and_tuple_columns_preserve_all_keys():
    source = ('BASE = {"one": "events.orders"}\n'
              'KEYS = {**BASE, **{name: "bookings.exports" for name in ("two", "three")}}\n'
              'for name, key in KEYS.items():\n    feature_enabled(space, key)')
    assert tuple(key for _, _, _, key, _ in reads(source)) == ('events.orders', 'bookings.exports')


def test_domain_guard_import_identity_supplies_its_own_constant():
    from tests.census.reader_keys_census_D13 import wrapper_keys
    from tests.census.links_census_D13 import BACKEND
    path = 'apps/events/checkin_lists.py'
    tree = ast.parse((BACKEND / path).read_text(encoding='utf-8'))
    create = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == 'create')
    call = next(node for node in ast.walk(create) if isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name) and node.func.id == 'require_feature')
    assert wrapper_keys(path, call.lineno, 'feature') == {'events.checkin_lists'}


def test_report_declaration_vocabulary_contains_every_live_report_source_and_feature():
    from apps.operations.report_registry import REPORT_DEFINITIONS
    from tests.census.report_vocabulary_census_D13 import report_vocabulary
    modules, features, sources = report_vocabulary()
    live_sources = {source for definition in REPORT_DEFINITIONS for source in definition.required_modules}
    live_features = {definition.required_feature for definition in REPORT_DEFINITIONS if definition.required_feature}
    assert live_sources <= sources
    assert live_features <= features
    assert {part for source in live_sources for part in source.split('|') if '.' not in part} <= modules


def test_nullable_grafana_area_map_only_enumerates_its_module_values():
    from apps.analytics.grafana_dashboards import MODULE
    from tests.census.registry_readers_census_D13 import dictionary_values
    assert dictionary_values('apps/analytics/grafana_dashboards.py', 'MODULE', allow_none=True) == {
        value for value in MODULE.values() if value is not None}


def test_loop_supplied_keyword_caller_is_finite_but_shadowed_iterable_is_not():
    from tests.census.caller_keys_census_D13 import call_keys
    source = ('from apps.shop.gates import require_feature\n'
              'def run(space):\n'
              '    for key in ("shop.online", "shop.returns"):\n'
              '        require_feature(space, key=key)')
    target = ('apps.shop.gates', 'require_feature')
    assert call_keys(source, 'apps.shop.consumer', target, 1, 'key') == ({'shop.online', 'shop.returns'}, ())
    source = source.replace('def run(space):', 'def run(space, KEYS):').replace(
        '("shop.online", "shop.returns")', 'KEYS')
    found, unknown = call_keys(source, 'apps.shop.consumer', target, 1, 'key', constants={'KEYS': ('shop.online',)})
    assert found == set()
    assert [line for line, _ in unknown] == [4]
