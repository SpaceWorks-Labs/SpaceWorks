"""Reviewed finite producers; interpretation only, never import model registries."""
import ast
from functools import lru_cache

from apps.makerspaces.capability_definitions import FEATURES
from apps.makerspaces.module_registry import BY_KEY
from tests.census.discovery_census_D13 import _tree, _assignments, imported_constants, literal_constant
from tests.census.finite_keys_census_D13 import literal, strings, iteration_bindings
from tests.census.reader_keys_census_D13 import BACKEND
from tests.census.creator_sites_census_D01 import _imports, _target

# These consumers validate against, or iterate, the canonical module registry.
MODULE_CONSUMERS = {
    ('apps/makerspaces/admin_capabilities.py', 'MakerspaceAdminForm.clean_capabilities', 'key'),
    ('apps/makerspaces/setup_area_application.py', 'apply_areas', 'key'),
    ('apps/makerspaces/space_pack_validation.py', 'validate_configuration', 'key'),
    ('apps/operations/platform_overview_ops.py', 'module_matrix', 'module.key'),
    ('apps/operations/reports_module_health.py', 'build_module_operational_health', 'definition.key'),
    ('apps/operations/reports_platform_usage.py', 'build_platform_usage', 'module.key'),
    ('apps/operations/report_coverage.py', 'check_report_module_coverage', 'module_key'),
}


def dictionary_column(path, name, column, *, nullable=False):
    """An unrelated model/action/translation column cannot obscure a switch column."""
    tree = _tree(BACKEND / path)
    table = next(value for node in tree.body for key, value in _assignments(node) if key == name)
    assert isinstance(table, (ast.Dict, ast.Tuple, ast.List)), (path, name, 'producer shape changed')
    values = set()
    for row in (table.values if isinstance(table, ast.Dict) else table.elts):
        assert isinstance(row, (ast.Tuple, ast.List)), (path, name, 'row shape changed')
        node = row.elts[column]
        if nullable and isinstance(node, ast.Constant) and node.value is None:
            continue
        keys = strings(literal(node, imported_constants(BACKEND / path)))
        assert keys is not None, (path, name, column, ast.unparse(node))
        values.update(keys)
    return values


def call_bindings(tree, call, constants):
    """Local parameters/assignments shadow imports before finite loop binding."""
    parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
    ancestors, owner = [], call
    bindings = dict(constants)
    while owner in parents:
        owner = parents[owner]
        ancestors.append(owner)
        if isinstance(owner, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            for arg in (*owner.args.posonlyargs, *owner.args.args, *owner.args.kwonlyargs):
                bindings.pop(arg.arg, None)
            for arg in (owner.args.vararg, owner.args.kwarg):
                if arg is not None:
                    bindings.pop(arg.arg, None)
            for node in ast.walk(owner):
                if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
                    bindings.pop(node.id, None)
    for owner in reversed(ancestors):
        if isinstance(owner, (ast.GeneratorExp, ast.ListComp, ast.SetComp, ast.DictComp)):
            for generator in owner.generators:
                bindings.update(iteration_bindings(generator.target, generator.iter, bindings))
        elif isinstance(owner, ast.For):
            bindings.update(iteration_bindings(owner.target, owner.iter, bindings))
    return bindings


@lru_cache(maxsize=None)
def constructor_field(constructor, field, position):
    """All literal constructor sites; a new dynamic registration fails closed."""
    target = {'WebsiteAdapter': ('apps.makerspaces.website_visibility', 'WebsiteAdapter'),
              'ActivitySource': ('apps.makerspaces.profile_activity_sources', 'ActivitySource')}[constructor]
    result = set()
    for path in sorted((BACKEND / 'apps').rglob('*.py')):
        if 'migrations' in path.parts or 'tests' in path.parts:
            continue
        source = path.read_text(encoding='utf-8')
        if constructor not in source:
            continue
        tree = _tree(path)
        module = '.'.join(path.relative_to(BACKEND).with_suffix('').parts)
        imports = _imports(tree, module, path.name == '__init__.py')
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or _target(node.func, imports, module, ()) != target:
                continue
            value = next((kw.value for kw in node.keywords if kw.arg == field),
                         node.args[position] if len(node.args) > position else None)
            keys = strings(literal(value, call_bindings(tree, node, imported_constants(path))))
            assert keys is not None, (path, node.lineno, constructor, field, 'dynamic registration')
            result.update(keys)
    assert result, (constructor, field, 'producer disappeared')
    return result


def method_keys(path, method, position):
    """Complete self.method calls, including finite comprehension arguments."""
    tree = _tree(BACKEND / path)
    found = set()
    for call in ast.walk(tree):
        if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
                and isinstance(call.func.value, ast.Name) and call.func.value.id == 'self'
                and call.func.attr == method):
            continue
        if any(kw.arg is None for kw in call.keywords) or any(isinstance(arg, ast.Starred) for arg in call.args):
            return None
        bindings = call_bindings(tree, call, imported_constants(BACKEND / path))
        argument = next((kw.value for kw in call.keywords if kw.arg == 'key'),
                        call.args[position] if len(call.args) > position else None)
        values = strings(literal(argument, bindings))
        if values is None:
            return None
        found.update(values)
    return found or None


def round4_keys(path, function, kind, expression):
    if kind == 'module' and (path, function, expression) in MODULE_CONSUMERS:
        return set(BY_KEY)
    if kind == 'module' and (path, function, expression) in {
        ('apps/makerspaces/capability_projection.py', 'feature_flags_for_servable.effective', 'module'),
        ('apps/makerspaces/domain_settings.py', 'describe', 'module'),
    }:
        return {key for row in FEATURES.values() for key in (row.parent_module, *row.requires_modules) if key}
    if (path, function, expression) == ('apps/events/contracts/form_registration.py', 'provider.resolve', 'feature'):
        return dictionary_column(path, 'FORMS', 3)
    if (path, function, expression) == ('apps/makerspaces/member_register_bulk.py', 'apply_bulk', 'switch'):
        return {'membership.' + key for key in dictionary_column(path, 'ACTIONS', 0, nullable=True)}
    if path == 'apps/events/services_capability_rules.py' and function in {'admit_declared', '_role_subject'}:
        declarations = literal_constant(BACKEND / 'apps/events/services_capabilities.py', 'COMMAND_CAPABILITIES')
        keys = {item.split('?', 1)[0] for row in declarations.values() for item in row}
        if function == '_role_subject':
            return {pair.split('=', 1)[1] for key in keys if key.startswith('@role_subject:')
                    for pair in key.split(':', 1)[1].split('|')}
        if expression == "key.removeprefix('judge:')":
            return {key.removeprefix('judge:') for key in keys if key.startswith('judge:')}
        if expression == 'key':
            return {key for key in keys if not key.startswith(('@', 'judge:')) and ('.' not in key) == (kind == 'module')}
        # @feature forwards a runtime command context; it remains a named gap.
    if path == 'apps/integrations/link_webhooks.py' and expression == 'key':
        return dictionary_column(path, 'LINK_EVENTS', 1)
    if path == 'apps/makerspaces/scheduled_scope.py' and expression == 'part':
        return set(FEATURES) if kind == 'feature' else set(BY_KEY)
    if path == 'apps/makerspaces/space_pack_prepare.py' and expression == 'spec.module':
        # section() forwards its fourth argument to PackSection.module.
        result = set()
        producer = BACKEND / 'apps/data_export/space_pack_configuration.py'
        for node in ast.walk(_tree(producer)):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == 'section':
                value = next((kw.value for kw in node.keywords if kw.arg == 'module'),
                             node.args[3] if len(node.args) > 3 else None)
                if value is not None:
                    keys = strings(literal(value, imported_constants(producer)))
                    assert keys is not None, (producer, node.lineno, 'dynamic section module')
                    result.update(keys)
        return result
    if path == 'apps/events/programme/readiness.py' and expression in {'feature', 'provider.feature'}:
        # readiness_registration.install forwards every EXPECTED_SUMMARIES row.
        return dictionary_column(path, 'EXPECTED_SUMMARIES', 3)
    if (path, function, expression) == (
            'apps/events/serializers_event_details.py', 'EventAdminSerializer._feature_enabled', 'key'):
        return method_keys(path, '_feature_enabled', 1)
    if path == 'apps/makerspaces/website_visibility.py' and expression in {'module', 'adapter.module', "f'{module}.website'"}:
        modules = constructor_field('WebsiteAdapter', 'module', 1)
        return modules if kind == 'module' else {key + '.website' for key in modules}
    if path == 'apps/makerspaces/website_views.py' and expression == "f'{adapter.module}.embed'":
        return {key + '.embed' for key in constructor_field('WebsiteAdapter', 'module', 1)}
    if path == 'apps/makerspaces/profile_activity_public.py' and expression == 'source.module':
        return constructor_field('ActivitySource', 'module', 1)
    if (path, function, expression) == ('apps/operations/dashboard_widgets.py', 'visible_widgets', 'd.required_feature'):
        from tests.census.report_vocabulary_census_D13 import report_vocabulary
        return set(report_vocabulary()[1])
    return None
