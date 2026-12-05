"""Finite report sources from every declaration, including definition wrappers.

The union includes replaced/historical declarations deliberately: discovery is a
conservative vocabulary, not a claim that an obsolete report is publicly served.
Any new nonfinite field fails enumeration rather than losing a reader.
"""
import ast
from functools import lru_cache

from tests.census.caller_keys_census_D13 import literal_callers
from tests.census.discovery_census_D13 import _tree, _constant, _assignments, imported_constants
from tests.census.finite_keys_census_D13 import literal, strings, iteration_bindings
from tests.census.reader_keys_census_D13 import BACKEND


@lru_cache(maxsize=1)
def report_vocabulary():
    modules, features, sources = set(), set(), set()
    for path in sorted((BACKEND / 'apps/operations').glob('report_definitions*.py')):
        module = '.'.join(path.relative_to(BACKEND).with_suffix('').parts)
        tree = _tree(path)
        constants = dict(imported_constants(path))
        for statement in tree.body:
            for name, _ in _assignments(statement):
                constants[name] = _constant(module, name, BACKEND, frozenset())
        parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
        for call in ast.walk(tree):
            if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Name) or call.func.id != 'ReportDefinition':
                continue
            fields = {item.arg: item.value for item in call.keywords}
            if len(call.args) > 3:
                fields['required_modules'] = call.args[3]
            owner = call
            while owner in parents and not isinstance(owner, ast.FunctionDef):
                owner = parents[owner]
            from tests.census.forwarded_reports_census_D13 import forwarded_fields
            forwarded = forwarded_fields(path, owner, call)
            features.update(forwarded.get('required_feature', ()))
            for source in forwarded.get('required_modules', ()):
                sources.add(source)
                for part in source.split('|'):
                    (features if '.' in part else modules).add(part)
            for field in ('required_modules', 'required_feature'):
                if field not in fields:
                    continue
                expression = fields[field]
                bindings = dict(constants)
                owner = call
                while owner in parents and not isinstance(owner, ast.FunctionDef):
                    owner = parents[owner]
                    if isinstance(owner, (ast.GeneratorExp, ast.ListComp, ast.For)):
                        generators = owner.generators if hasattr(owner, 'generators') else (owner,)
                        for generator in generators:
                            bindings.update(iteration_bindings(generator.target, generator.iter, bindings))
                if isinstance(owner, ast.FunctionDef):
                    parameters = [arg.arg for arg in owner.args.args]
                    keyword_only = {arg.arg for arg in owner.args.kwonlyargs}
                    for name in {node.id for node in ast.walk(expression) if isinstance(node, ast.Name)}:
                        if name in parameters or name in keyword_only:
                            position = parameters.index(name) if name in parameters else None
                            bindings[name] = literal_callers(module, owner.name, position, name)
                            if isinstance(bindings[name], (set, frozenset)):
                                bindings[name] = tuple(sorted(bindings[name]))
                values = strings(literal(expression, bindings))
                assert values is not None, (path.name, call.lineno, field, ast.unparse(expression),
                                            'report declaration needs finite caller resolution')
                for value in values:
                    if not value:
                        continue
                    if field == 'required_feature':
                        features.add(value)
                    else:
                        sources.add(value)
                        for part in value.split('|'):
                            (features if '.' in part else modules).add(part)
    return frozenset(modules), frozenset(features), frozenset(sources)


def report_reader_keys(path, function, kind, expression):
    consumers = {
        ('apps/operations/report_sources.py', 'source_enabled', 'part'),
        ('apps/operations/report_sources.py', 'require_source', 'parts(key)'),
        ('apps/operations/report_sources.py', 'require_source', 'key'),
        ('apps/operations/report_sources.py', 'definition_live', 'definition.required_feature'),
        ('apps/operations/report_subjects.py', 'authorize', 'definition.required_feature'),
        ('apps/operations/report_schedule_services.py', '_claim', 'definition.required_feature'),
        ('apps/operations/report_schedule_services.py', '_skip_reason', 'definition.required_feature'),
        ('apps/operations/views_report_schedules.py', 'ReportScheduleRunNowView.post', 'definition.required_feature'),
    }
    if (path, function, expression) in consumers:
        modules, features, _ = report_vocabulary()
        return set(features if kind == 'feature' else modules)
    return None
