"""Resolve reviewed dynamic readers from source declarations and complete callers."""
import ast
from functools import lru_cache
from pathlib import Path

from tests.census.creator_sites_census_D01 import _imports, _target
from tests.census.discovery_census_D13 import _tree, imported_constants, reads
from tests.census.caller_keys_census_D13 import literal_callers

BACKEND = Path(__file__).resolve().parents[2]


def module_path(module):
    path = BACKEND.joinpath(*module.split('.')).with_suffix('.py')
    return path if path.is_file() else None


def wrapper_keys(path, line, kind):
    """A one-argument domain guard reads its own constant, not a missing argument.

    Resolve the call's import identity and require a complete literal summary of
    its implementation. A wrapper with any unknown read remains an obligation.
    """
    tree = _tree(BACKEND / path)
    module = '.'.join(Path(path).with_suffix('').parts)
    imports = _imports(tree, module, False)
    calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call) and node.lineno == line]
    if not calls:
        return None
    target = _target(calls[0].func, imports, module, ())
    if target is None:
        return None
    owner, name = target
    source = module_path(owner)
    if source is None:
        return None
    definition = next((node for node in _tree(source).body if isinstance(node, ast.FunctionDef)
                       and node.name == name), None)
    if definition is None or len(definition.args.args) != 1:
        return None
    summary = list(reads(source.read_text(encoding='utf-8'), imported_constants(source), module=owner))
    matching = [key for function, _, domain, key, _ in summary if domain == kind and function == name]
    return set(matching) if matching and None not in matching else None


@lru_cache(maxsize=None)
def parameter_keys(path, function, kind, expression):
    """Complete literal caller vocabularies; dynamic/splatted callers refuse credit."""
    module = '.'.join(Path(path).with_suffix('').parts)
    if '.' in function:
        return None
    definition = next((node for node in _tree(BACKEND / path).body if isinstance(node, ast.FunctionDef)
                       and node.name == function), None)
    if definition is None:
        return None
    parameter = expression
    membership = expression.startswith("f'membership.")
    if membership:
        parameter = 'key'
    arguments = [arg.arg for arg in definition.args.args]
    keyword_only = {arg.arg for arg in definition.args.kwonlyargs}
    if parameter not in arguments and parameter not in keyword_only:
        return None
    position = arguments.index(parameter) if parameter in arguments else None
    # None is not a switch read when every use of this parameter is protected
    # by its own positive branch (optional member/helper gates).
    parents = {child: node for node in ast.walk(definition) for child in ast.iter_child_nodes(node)}
    def guarded(node):
        while node in parents:
            child, node = node, parents[node]
            if (isinstance(node, (ast.If, ast.IfExp)) and isinstance(node.test, ast.Name)
                    and node.test.id == parameter and child in (
                        node.body if isinstance(node, ast.If) else [node.body])):
                return True
        return False
    uses = [node for node in ast.walk(definition) if isinstance(node, ast.Name)
            and node.id == parameter and isinstance(node.ctx, ast.Load)
            and isinstance(parents.get(node), ast.Call)]
    keys = literal_callers(module, function, position, parameter, allow_none=bool(uses) and all(map(guarded, uses)))
    if not keys:
        return None
    # A membership wrapper's public key omits the namespace.
    if membership or any(name in ast.unparse(definition) for name in
                         ('membership_feature_on(', 'require_membership_feature(',
                         'require_membership_feature_locked(')):
        keys = {'membership.' + key for key in keys} if kind == 'feature' else keys
    return keys


def vocabulary_keys(path, function, kind, expression):
    """Finite domains named by the product, never strings guessed from an outcome."""
    if path == 'apps/payments/availability.py' and expression in {"f'charges.{domain}'", "f'payments.{domain}'"}:
        from tests.census.discovery_census_D13 import literal_constant
        domains = literal_constant(BACKEND / path, 'CHARGE_DOMAINS')
        namespace = 'charges' if function == 'charge_tracking_enabled' else 'payments'
        return {namespace + '.' + domain for domain in domains}
    if path == 'apps/makerspaces/membership_features.py' and kind == 'feature':
        from apps.makerspaces.capability_definitions import FEATURES
        return {key for key in FEATURES if key.startswith('membership.')}
    if path == 'apps/makerspaces/platform.py':
        if (function, expression) in {('module_enabled', 'module_key'), ('available_modules', 'key')}:
            from apps.makerspaces.module_registry import BY_KEY
            return set(BY_KEY)
        if (function, expression) == ('feature_enabled', 'key'):
            from apps.makerspaces.capability_definitions import FEATURES
            return set(FEATURES)
        if (function, expression) == ('bootstrap_payload', 'key'):
            from apps.makerspaces.capability_definitions import FEATURES
            return {key for key, row in FEATURES.items() if row.frontend_exposed}
    if path == 'apps/makerspaces/guards.py':
        if kind == 'module' and expression == 'module_key':
            from apps.makerspaces.module_registry import BY_KEY
            return set(BY_KEY)
        if kind == 'feature' and expression == 'feature_key':
            from apps.makerspaces.capability_definitions import FEATURES
            return set(FEATURES)
    if path == 'apps/makerspaces/capability_eligibility.py':
        from apps.makerspaces.capability_definitions import FEATURES
        if kind == 'feature' and expression == 'key':
            return set(FEATURES)
        if kind == 'feature' and expression == 'feature':
            return {key for row in FEATURES.values() for key in row.requires_features}
        if kind == 'module' and expression == 'module':
            return {key for row in FEATURES.values() for key in (row.parent_module, *row.requires_modules) if key}
    if path == 'apps/makerspaces/folded_capabilities.py' and expression == 'key':
        from apps.makerspaces.capability_definitions import FEATURES
        return set(FEATURES)
    if path == 'apps/makerspaces/module_install.py' and kind == 'module':
        from apps.makerspaces.module_registry import BY_KEY
        if expression in {'key', 'k', 'definition.key'}:
            return set(BY_KEY)
    return parameter_keys(path, function, kind, expression)
