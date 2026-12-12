"""Reviewed source registries for consumers whose row keys are enum attributes."""
import ast

from tests.census.discovery_census_D13 import _tree, _assignments, imported_constants
from tests.census.finite_keys_census_D13 import literal, union
from tests.census.reader_keys_census_D13 import BACKEND


def dictionary_values(path, name, *, field=None, allow_none=False):
    tree = _tree(BACKEND / path)
    expression = next(value for node in tree.body for key, value in _assignments(node) if key == name)
    assert isinstance(expression, ast.Dict), (path, name, 'registry shape changed')
    constants = imported_constants(BACKEND / path)
    values = []
    for node in expression.values:
        if field:
            assert isinstance(node, ast.Dict), (path, name, field)
            node = next(value for key, value in zip(node.keys, node.values)
                        if isinstance(key, ast.Constant) and key.value == field)
        if allow_none and isinstance(node, ast.Constant) and node.value is None:
            continue
        values.append(literal(node, constants))
    result = union(values)
    assert result is not None, (path, name, field, 'registry acquired an unknown value')
    return set(result)


def registry_vocabulary(path, function, kind, expression):
    from tests.census.round5_vocabulary_census_D13 import round5_keys
    resolved = round5_keys(path, function, kind, expression)
    if resolved is not None:
        return resolved
    if (path, function, expression) == ('apps/events/services_preflight.py', 'preflight', '<missing key>'):
        from tests.census.discovery_census_D13 import literal_constant, reads
        result = set()
        for module in literal_constant(BACKEND / path, 'LOCAL_GATES'):
            target = BACKEND / ('apps/events/' + module.replace('.', '/') + '.py')
            values = [key for owner, _, domain, key, _ in reads(
                target.read_text(encoding='utf-8'), imported_constants(target))
                      if owner == 'require_feature' and domain == kind]
            assert values and None not in values, (target, 'local gate needs a complete summary')
            result.update(values)
        return result
    if (path, function, expression) == (
            'apps/events/serializers_event_details.py', 'EventAdminSerializer._feature_enabled', 'key'):
        from tests.census.round4_vocabulary_census_D13 import method_keys
        return method_keys(path, '_feature_enabled', 1)
    if path == 'apps/analytics/grafana_bundle.py' and expression == 'MODULE[area]':
        return dictionary_values('apps/analytics/grafana_dashboards.py', 'MODULE', allow_none=True)
    if path == 'apps/maintenance/work_orders.py' and expression == 'FEATURES[order.subject_type]':
        return dictionary_values(path, 'FEATURES')
    if path == 'apps/payments/pricing/http.py' and expression == 'DOMAIN_MODULES[domain]':
        return dictionary_values('apps/payments/pricing/components.py', 'DOMAIN_MODULES')
    if path == 'apps/payments/pricing/public_quote.py' and expression == "DOMAIN_MODULES.get(domain, '')":
        # domain_known() refuses before this lookup; the empty fallback is unreachable.
        return dictionary_values('apps/payments/pricing/components.py', 'DOMAIN_MODULES')
    if path == 'apps/maintenance/reminders_subjects.py' and expression == "AREAS[area_of(row.subject_type)]['switch']":
        return dictionary_values(path, 'AREAS', field='switch')
    if path == 'apps/integrations/dispatch_channels.py' and expression == 'key':
        return dictionary_values('apps/integrations/notification_enums.py', 'CHANNEL_MODULE_KEYS')
    if (path, function, expression) == ('apps/hardware_requests/handover_views.py', '_scoped_action_request', 'module'):
        # `module = handover_surface_module(request)` is the function's only binding of the name (checked), so both reads
        # (the 403-path `before` lambda and the admission read) are the surface lookup's values.
        definition = next(n for n in _tree(BACKEND / path).body
                          if isinstance(n, ast.FunctionDef) and n.name == '_scoped_action_request')
        bindings = [ast.unparse(n.value) for n in ast.walk(definition) if isinstance(n, ast.Assign)
                    and any(isinstance(t, ast.Name) and t.id == 'module' for t in n.targets)]
        if bindings == ['handover_surface_module(request)']:
            return dictionary_values('apps/hardware_requests/view_helpers.py', 'HANDOVER_SURFACE_MODULE_KEYS')
    if path.startswith('apps/hardware_requests/') and expression.startswith('handover_surface_module('):
        return dictionary_values('apps/hardware_requests/view_helpers.py', 'HANDOVER_SURFACE_MODULE_KEYS')
    from tests.census.round4_vocabulary_census_D13 import round4_keys
    return round4_keys(path, function, kind, expression)
