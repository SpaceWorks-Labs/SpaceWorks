"""Round 8 dynamic readers: caller vocabularies that follow forwarded parameters (decision 686/755).

`caller_keys_census_D13.literal_callers` refuses every call that forwards its own parameter. Here a
forward is followed instead: a call that passes parameter P of an enclosing top-level function G adds G's
own caller vocabulary for P, with cycle protection. Any other non-literal argument leaves the reader
unresolved, so a new dynamic caller turns the census red rather than being credited.
"""
import ast
import re
from functools import lru_cache

from tests.census.caller_keys_census_D13 import BACKEND, _sources
from tests.census.creator_sites_census_D01 import _imports, _target
from tests.census.discovery_census_D13 import _assignments, _literal, _tree, imported_constants
from tests.census.finite_keys_census_D13 import iteration_bindings


UNRESOLVED = []  # the calls that kept a reader open, for the reviewer reading a red census


def _path(module):
    return BACKEND.joinpath(*module.split('.')).with_suffix('.py')


def _definition(module, function):
    return next(node for node in _tree(_path(module)).body
                if isinstance(node, ast.FunctionDef) and node.name == function)


def _default(definition, keyword, constants):
    args = definition.args
    defaults = dict(zip([a.arg for a in args.args[len(args.args) - len(args.defaults):]], args.defaults))
    defaults.update((a.arg, v) for a, v in zip(args.kwonlyargs, args.kw_defaults) if v is not None)
    return _literal(defaults[keyword], constants) if keyword in defaults else None


def _position(definition, keyword):
    names = [a.arg for a in definition.args.args]
    return names.index(keyword) if keyword in names else None


def _branches(supplied, default):
    """The alternatives of a supplied expression: both arms of a ternary, else the expression or default."""
    if supplied is None:
        return [default]
    if isinstance(supplied, ast.IfExp):
        return _branches(supplied.body, default) + _branches(supplied.orelse, default)
    return [supplied]


def _scan(source, owner, target, position, keyword, default, allow_none, constants, skip=()):
    """(literal keys, forwards [(owner, enclosing function, parameter)], unknown calls) for one file."""
    tree = ast.parse(source)
    names = _imports(tree, owner, False)
    bindings = dict(constants)
    for statement in tree.body:
        for name, value in _assignments(statement):
            bindings[name] = _literal(value, bindings)
    parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
    found, forwards, unknown = set(), [], []
    for call in ast.walk(tree):
        if (not isinstance(call, ast.Call) or _target(call.func, names, owner, ()) != target
                or ast.unparse(call) in skip):
            continue
        supplied = next((i.value for i in call.keywords if i.arg == keyword),
                        call.args[position] if position is not None and len(call.args) > position else None)
        # **kwargs cannot supply an argument the call already names or passes positionally.
        if (any(isinstance(a, ast.Starred) for a in call.args)
                or supplied is None and any(i.arg is None for i in call.keywords)):
            unknown.append((call.lineno, ast.unparse(call)))
            continue
        local, scopes, ancestor = dict(bindings), [], call
        enclosings = []
        while ancestor in parents:
            ancestor = parents[ancestor]
            scopes.append(ancestor)
            if isinstance(ancestor, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                if isinstance(ancestor, ast.FunctionDef):
                    enclosings.append(ancestor)
                for argument in (*ancestor.args.posonlyargs, *ancestor.args.args, *ancestor.args.kwonlyargs):
                    local.pop(argument.arg, None)
                for node in ast.walk(ancestor):
                    if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
                        local.pop(node.id, None)
        for ancestor in reversed(scopes):
            if isinstance(ancestor, (ast.GeneratorExp, ast.ListComp, ast.SetComp, ast.DictComp)):
                for generator in ancestor.generators:
                    local.update(iteration_bindings(generator.target, generator.iter, local))
            elif isinstance(ancestor, ast.For):
                local.update(iteration_bindings(ancestor.target, ancestor.iter, local))
        if isinstance(supplied, ast.Name):
            owner_function = next((f for f in enclosings if supplied.id in {
                a.arg for a in (*f.args.args, *f.args.kwonlyargs)}), None)
            if owner_function is not None:
                if not isinstance(parents.get(owner_function), ast.Module):
                    unknown.append((call.lineno, ast.unparse(call)))
                else:
                    forwards.append((owner, owner_function.name, supplied.id))
                continue
        values = []
        for branch in _branches(supplied, default):
            value = _literal(branch, local) if isinstance(branch, ast.AST) else branch
            if allow_none and (branch is None or isinstance(branch, ast.Constant) and branch.value is None):
                continue
            values.extend(value if isinstance(value, tuple) else (value,))
        if not all(isinstance(key, str) for key in values):
            unknown.append((call.lineno, ast.unparse(call)))
        else:
            found.update(values)
    return found, forwards, unknown


@lru_cache(maxsize=None)
def _none_safe(module, function, parameter, seen=frozenset()):
    """True when a None `parameter` never reaches a switch read.

    Every call-argument use must sit inside its own positive `if`/ternary branch, or be forwarded into a
    top-level callee parameter that is itself None-safe. Anything else (a read operand, an unresolvable
    callee) is not safe, so a caller that omits the argument stays an unknown."""
    if (module, function, parameter) in seen:
        return True
    seen = seen | {(module, function, parameter)}
    definition = _definition(module, function)
    tree = _tree(_path(module))
    names = _imports(tree, module, False)
    parents = {child: node for node in ast.walk(definition) for child in ast.iter_child_nodes(node)}

    def inside_positive_branch(node):
        while node in parents:
            child, node = node, parents[node]
            if (isinstance(node, (ast.If, ast.IfExp)) and isinstance(node.test, ast.Name)
                    and node.test.id == parameter
                    and child in (node.body if isinstance(node, ast.If) else [node.body])):
                return True
            test = node.test if isinstance(node, (ast.If, ast.IfExp)) else None
            if (isinstance(test, ast.Compare) and isinstance(test.left, ast.Name) and test.left.id == parameter
                    and len(test.ops) == 1 and isinstance(test.ops[0], ast.Is)
                    and isinstance(test.comparators[0], ast.Constant) and test.comparators[0].value is None
                    and child in (node.orelse if isinstance(node, ast.If) else [node.orelse])):
                return True  # the else of `if key is None`: key is not None there
        return False

    def forwarded_safely(call, use):
        target = _target(call.func, names, module, ())
        if target is None or not _path(target[0]).is_file():
            return False
        try:
            callee = _definition(*target)
        except StopIteration:
            return False
        keyword = next((k.arg for k in call.keywords if k.value is use), None)
        if keyword is None and use in call.args:
            index = call.args.index(use)
            positional = [a.arg for a in callee.args.args]
            keyword = positional[index] if index < len(positional) else None
        return keyword is not None and _none_safe(*target, keyword, seen)

    uses = [node for node in ast.walk(definition) if isinstance(node, ast.Name) and node.id == parameter
            and isinstance(node.ctx, ast.Load) and isinstance(parents.get(node), (ast.Call, ast.keyword))]
    if not uses:
        return False
    for use in uses:
        parent = parents[use]
        call = parents.get(parent) if isinstance(parent, ast.keyword) else parent
        if not (inside_positive_branch(use) or isinstance(call, ast.Call) and forwarded_safely(call, use)):
            return False
    return True


@lru_cache(maxsize=None)
def _closure(module, function, keyword, seen, skip=()):
    definition = _definition(module, function)
    allow_none = _none_safe(module, function, keyword)
    position = _position(definition, keyword)
    constants = dict(imported_constants(_path(module)))
    for node in _tree(_path(module)).body:
        for name, value in _assignments(node):
            constants[name] = _literal(value, constants)
    default = _default(definition, keyword, constants)
    keys, pending = set(), []
    pattern = re.compile(r'\b' + re.escape(function) + r'\(')
    for path, source in _sources():
        if not pattern.search(source):
            continue
        owner = '.'.join(path.relative_to(BACKEND).with_suffix('').parts)
        found, forwards, unknown = _scan(source, owner, (module, function), position, keyword, default,
                                         allow_none, imported_constants(path), skip)
        if unknown:
            UNRESOLVED.append((module, function, keyword, path.relative_to(BACKEND).as_posix(), *unknown))
            return None
        keys |= found
        pending += forwards
    for owner, name, parameter in set(pending):
        if (owner, name, parameter) == (module, function, keyword) or (owner, name, parameter) in seen:
            continue  # a self-forward adds nothing the literal callers do not already name
        inner = _closure(owner, name, parameter, seen | {(module, function, keyword)}, skip)
        if inner is None:
            return None
        keys |= inner
    return frozenset(keys)


def forwarded_callers(module, function, keyword, *, skip=()):
    """Complete vocabulary for `keyword` of top-level `function`, following forwarded parameters."""
    result = _closure(module, function, keyword, frozenset(), tuple(skip))
    return None if result is None else set(result)
