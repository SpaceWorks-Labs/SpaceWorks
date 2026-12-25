"""Which action names reach ``audit.record`` through helper functions.

A helper such as ``record_auth_event(user, action)`` passes on a name its caller chose, so the literal scan never
sees it and the action had no catalogue label. This follows such helpers, helpers of helpers included, back to the
calls that name the action. A name the source does not spell out (a row's status, a view's class attribute) is an
``unread`` site, which the test lists with names it can be. Plain syntax only: nothing is imported
from the scanned modules.
"""
import ast
import copy
from pathlib import Path

from apps.tenant_migration.audit_reference_wrappers import RECORD, Sources, _argument, _assigned, _Bind

APPS_DIR = Path(__file__).resolve().parents[2] / "apps"


def scanned_trees(apps_dir=APPS_DIR):
    return {path: ast.parse(path.read_text(encoding="utf-8-sig"))
            for path in sorted(Path(apps_dir).rglob("*.py")) if "migrations" not in path.parts}


def _parameters(function):
    args = function.args
    return {item.arg for item in (*args.posonlyargs, *args.args, *args.kwonlyargs)}


def _defaults(function):
    args = function.args
    positional = [*args.posonlyargs, *args.args]
    found = {item.arg: value for item, value in zip(positional[len(positional) - len(args.defaults):], args.defaults)}
    found.update({item.arg: value for item, value in zip(args.kwonlyargs, args.kw_defaults) if value is not None})
    return found


def _recorded_action(call):
    named = {item.arg: item.value for item in call.keywords}
    return named.get("action") or (call.args[1] if len(call.args) > 1 else None)


def _text(node):
    return isinstance(node, ast.Constant) and isinstance(node.value, str) and bool(node.value)


def _writes_nothing(node):
    """A caller that passes ``None`` as the name records nothing on that path."""
    return any(isinstance(item, ast.Constant) and item.value is None for item in ast.walk(node)) and not isinstance(
        node, (ast.BoolOp, ast.IfExp))


class _Reader:
    def __init__(self, sources):
        self.sources = sources
        self.members = {}  # (class name, member) -> values of a ``TextChoices``-style member
        self.attributes = {}  # (module or None, name) -> strings a class attribute or a keyword gives it
        self.views = {}  # class name -> module, for ``View.as_view(name="value")``
        for module, (_path, tree) in sources.trees.items():
            for node in ast.walk(tree):
                if isinstance(node, ast.keyword) and node.arg and _text(node.value):
                    self.attributes.setdefault((None, node.arg), set()).add(node.value.value)
                if not isinstance(node, ast.ClassDef):
                    continue
                self.views[node.name] = module
                for item in node.body:
                    if not isinstance(item, ast.Assign) or not isinstance(item.targets[0], ast.Name):
                        continue
                    value = item.value.elts[0] if isinstance(item.value, ast.Tuple) and item.value.elts else item.value
                    if isinstance(value, ast.Constant) and isinstance(value.value, str):
                        self.members.setdefault((node.name, item.targets[0].id), set()).add(value.value)
                        for scope in (module, None):
                            if value.value:
                                self.attributes.setdefault((scope, item.targets[0].id), set()).add(value.value)
        for _path, tree in sources.trees.values():
            for node in ast.walk(tree):
                if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "as_view"
                        and (module := self.views.get(getattr(node.func.value, "id", None)))):
                    for item in node.keywords:
                        if _text(item.value):
                            self.attributes.setdefault((module, item.arg), set()).add(item.value.value)

    def read(self, module, function, node, depth=0):
        """Every name this expression can give, or an empty set when one of them is not written in the source."""
        def again(child):
            return self.read(module, function, child, depth + 1)

        if node is None or depth > 8:
            return set()
        if isinstance(node, ast.Constant):
            return {node.value} if isinstance(node.value, str) else set()
        if isinstance(node, ast.IfExp):
            left, right = again(node.body), again(node.orelse)
            return left | right if left and right else set()
        if isinstance(node, ast.BoolOp) and isinstance(node.op, ast.Or):
            names = set()
            for value in node.values:
                if isinstance(value, ast.Constant) and not value.value:
                    continue
                found = again(value)
                if not found:
                    return set()
                names |= found
                if isinstance(value, ast.Constant):
                    break  # a written name is true: nothing after it is reached
            return names
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            return {left + right for left in again(node.left) for right in again(node.right)}
        if isinstance(node, ast.FormattedValue):
            return again(node.value)
        if isinstance(node, ast.JoinedStr):
            names = {""}
            for part in node.values:
                names = {name + text for name in names for text in again(part)}
            return names
        if isinstance(node, ast.Attribute):
            owner = node.value.attr if isinstance(node.value, ast.Attribute) else getattr(node.value, "id", None)
            if owner == "self":  # the classes beside it; an abstract mixin is filled in by subclasses elsewhere
                return set(self.attributes.get((module, node.attr)) or self.attributes.get((None, node.attr), ()))
            if node.attr == "audit_prefix":
                return set(self.attributes.get((None, node.attr), ()))
            return set(self.members.get((owner, node.attr), ()))
        if isinstance(node, ast.Subscript):
            table = self._value(module, function, node.value)
            if isinstance(table, ast.Dict):
                found = [again(value) for value in table.values]
                return set().union(*found) if all(found) else set()
            return set()
        if isinstance(node, ast.Name):
            value = _assigned(node.id, function)
            if value is not None:
                return again(value)
            source, value = self._module_value(module, node)
            return self.read(source, None, value, depth + 1) if value is not None else set()
        return set()

    def _module_value(self, module, node):
        source, attribute = self.sources.imports[module].get(node.id, (module, node.id))
        tree = self.sources.trees.get(source, (None, None))[1]
        if not tree or not attribute:
            return source, None
        body = ast.Module(body=[item for item in tree.body if isinstance(item, ast.Assign)], type_ignores=[])
        return source, _assigned(attribute, body)

    def _value(self, module, function, node):
        if not isinstance(node, ast.Name):
            return None
        value = _assigned(node.id, function)
        return value if value is not None else self._module_value(module, node)[1]


def follow(sources):
    """``(emitted, unread)``: ``{action: {files}}`` and ``{(file, function, expression)}`` for every record call."""
    reader = _Reader(sources)
    root = sources.root
    calls_to = {}
    for module, call, function in sources.calls:
        target = sources.target(module, call)
        if target:
            calls_to.setdefault(target, []).append((module, call, function))
    emitted, unread, seen = {}, set(), set()
    work = [(module, call, function, _recorded_action(call))
            for module, call, function in calls_to.get(RECORD, ())]
    while work:
        module, call, function, action = work.pop()
        key = (module, function.name) if function else None
        named = {node.id for node in ast.walk(action) if isinstance(node, ast.Name)} if action else set()
        if key and named & _parameters(function) and sources.functions.get(key) is function:
            mark = (key, ast.dump(action))
            if mark in seen:
                continue
            seen.add(mark)
            callers = calls_to.get(key, ())
            for other, outer, scope in callers:
                given = {}
                for name in named & _parameters(function):
                    value = _argument(outer, function, name)
                    value = value if value is not None else _defaults(function).get(name)
                    if value is not None:
                        given[name] = value
                work.append((other, outer, scope, _Bind(given).visit(copy.deepcopy(action))))
            if callers:
                continue
        path = sources.trees[module][0].resolve().relative_to(root).as_posix()
        if action is not None and _writes_nothing(action):
            continue
        found = reader.read(module, function, action)
        for name in found:
            emitted.setdefault(name, set()).add(path)
        if not found:
            unread.add((path, function.name if function else "<module>", ast.unparse(action) if action else ""))
    return emitted, unread


def followed_actions(apps_dir=APPS_DIR):
    return follow(Sources(scanned_trees(apps_dir), apps_dir))
