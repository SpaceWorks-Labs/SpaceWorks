"""Finite return maps and registry-derived public-stat sections, read as source."""
import ast

from tests.census.discovery_census_D13 import _tree, _assignments, imported_constants
from tests.census.finite_keys_census_D13 import literal, strings
from tests.census.reader_keys_census_D13 import BACKEND
from tests.census.round4_vocabulary_census_D13 import dictionary_column, method_keys


def return_dictionary(path, function):
    definition = next(node for node in _tree(BACKEND / path).body
                      if isinstance(node, ast.FunctionDef) and node.name == function)
    returns = [node.value for node in ast.walk(definition) if isinstance(node, ast.Return)]
    assert len(returns) == 1, (path, function, 'return shape changed')
    call = returns[0]
    assert (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
            and call.func.attr == 'get' and isinstance(call.func.value, ast.Dict)
            and len(call.args) == 1 and not call.keywords), (path, function, 'return map changed')
    result = literal(call.func.value, imported_constants(BACKEND / path))
    assert isinstance(result, dict), (path, function, 'dynamic return map')
    assert all(isinstance(value, str) for value in result.values()), (path, function, 'unknown return value')
    return result


def widget_sections():
    path = 'apps/makerspaces/public_stats_catalogue.py'
    tree = _tree(BACKEND / path)
    sections = dictionary_column(path, 'METRICS', 0)
    widgets = next(value for node in tree.body for key, value in _assignments(node) if key == 'WIDGETS')
    assert isinstance(widgets, ast.DictComp), 'Review replacement of the public widget registry'
    constructors = [node for node in ast.walk(tree) if isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Name) and node.func.id == 'Widget']
    for call in constructors:
        section = next((kw.value for kw in call.keywords if kw.arg == 'section'),
                       call.args[1] if len(call.args) > 1 else None)
        if call in list(ast.walk(widgets)):
            assert isinstance(section, ast.Name) and section.id == 'section'
            generator = widgets.generators[0]
            assert ast.unparse(generator.target) == '(key, (section, label, kind))'
            assert ast.unparse(generator.iter) == 'METRICS.items()' and not generator.ifs
        else:
            values = strings(literal(section, imported_constants(BACKEND / path)))
            assert values is not None, (path, call.lineno, 'unknown appended widget section')
            sections.update(values)
    return sections


def round5_keys(path, function, kind, expression):
    if (path, function, kind, expression) == ('apps/events/contributions/views_member.py',
            'RoleApplicationListView.get', 'feature', 'role_workflow._feature(role)'):
        mapping = return_dictionary('apps/events/contributions/role_workflow.py', '_feature')
        return set(mapping.values())
    if (path, function, kind, expression) == ('apps/operations/admin_forms.py',
            'StockTransferAdminForm._require_visible_enabled', 'module', 'module'):
        return method_keys(path, '_require_visible_enabled', 1)
    if (path, function, kind, expression) == ('apps/makerspaces/public_stats_catalogue.py',
            'source_available', 'module', 'surface'):
        return {'machine_service' if section == 'printing' else section
                for section in widget_sections() - {'community', 'lending'}}
    return None
