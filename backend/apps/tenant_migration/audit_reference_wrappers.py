"""Follow audit metadata through helper functions that hand their caller's ``meta`` to ``audit.record``.

``audit_reference_guards`` reads the metadata written at each ``audit.record`` call. A helper such as
``machines.services._audit(machine, actor, action, meta)`` writes what its callers pass, so an id named
there was invisible to it. This module finds those helpers, helpers of helpers included, and yields the
metadata of every call to one. Plain syntax only: nothing here imports the scanned modules.
"""
import ast
import copy
from pathlib import Path

RECORD = ("apps.audit.services", "record")
FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
# A parameter that carries audit metadata. Other mappings (``data``, ``values``) carry a command's input;
# the helper that receives one builds its own metadata, which the direct scan reads.
META_PARAMETERS = frozenset({"meta", "metadata", "audit_meta", "extra", "extra_meta", "facts", "details"})


class Sources:
    """Every scanned module's functions, imports and calls."""

    def __init__(self, trees, root):
        self.root = Path(root).resolve()
        self.trees = {self._module(path): (path, tree) for path, tree in trees.items()}
        self.functions = {
            (module, node.name): node for module, (_path, tree) in self.trees.items()
            for node in ast.walk(tree) if isinstance(node, FUNCTIONS)
        }
        self.imports = {module: self._imports(module, path, tree) for module, (path, tree) in self.trees.items()}
        self.calls = [(module, call, function) for module, (_path, tree) in self.trees.items()
                      for call, function in _calls(tree, None)]

    def _module(self, path):
        parts = (self.root.name, *Path(path).resolve().relative_to(self.root).with_suffix("").parts)
        return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)

    def _imports(self, module, path, tree):
        package = module if Path(path).name == "__init__.py" else module.rpartition(".")[0]
        names = {}
        for node in ast.walk(tree):
            if not isinstance(node, ast.ImportFrom):
                continue
            base = node.module or ""
            if node.level:
                parents = package.split(".")
                base = ".".join([*parents[:len(parents) - node.level + 1], *([node.module] if node.module else [])])
            for item in node.names:
                full = f"{base}.{item.name}"
                is_module = full in self.trees or full == RECORD[0]
                names[item.asname or item.name] = (full, None) if is_module else (base, item.name)
        return names

    def resolve(self, module, name, depth=0):
        if (module, name) == RECORD or (module, name) in self.functions:
            return module, name
        source, attribute = self.imports.get(module, {}).get(name, (None, None))
        return self.resolve(source, attribute, depth + 1) if attribute and depth < 5 else None

    def target(self, module, call):
        function = call.func
        if isinstance(function, ast.Name):
            return self.resolve(module, function.id)
        if isinstance(function, ast.Attribute) and isinstance(function.value, ast.Name):
            if function.value.id in {"self", "cls"}:
                return self.resolve(module, function.attr)
            source, attribute = self.imports[module].get(function.value.id, (None, None))
            return self.resolve(source, function.attr) if source and attribute is None else None
        return None


def _calls(node, function):
    for child in ast.iter_child_nodes(node):
        if isinstance(child, ast.Call):
            yield child, function
        yield from _calls(child, child if isinstance(child, FUNCTIONS) else function)


def _positional(function):
    names = [item.arg for item in (*function.args.posonlyargs, *function.args.args)]
    return names[1:] if names[:1] in (["self"], ["cls"]) else names


def _passed_on(node, function):
    """The parameter of ``function`` that ``node`` hands on whole, if any."""
    names = {*_positional(function), *(item.arg for item in function.args.kwonlyargs)} & META_PARAMETERS
    if function.args.kwarg:
        names.add(function.args.kwarg.arg)
    whole = [node]
    if isinstance(node, ast.Dict):
        whole = [value for key, value in zip(node.keys, node.values) if key is None]
    elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "dict":
        whole = [*node.args, *(item.value for item in node.keywords if item.arg is None)]
    for item in whole:
        item = item.values[0] if isinstance(item, ast.BoolOp) else item
        if isinstance(item, ast.Name) and item.id in names:
            return item.id
    return None


def _argument(call, function, name):
    for item in call.keywords:
        if item.arg == name:
            return item.value
    if function.args.kwarg and function.args.kwarg.arg == name:
        own = {*_positional(function), *(item.arg for item in function.args.kwonlyargs)}
        extra = [item for item in call.keywords if item.arg not in own]
        return ast.Dict(keys=[item.arg and ast.Constant(item.arg) for item in extra],
                        values=[item.value for item in extra])
    positions = _positional(function)
    if name in positions and positions.index(name) < len(call.args):
        return call.args[positions.index(name)]
    return None


def _assigned(name, scope):
    """The value of a name written once in a function or module, with literal keys added to it later; else None."""
    writes = [node.value for node in ast.walk(scope) if isinstance(node, ast.Assign)
              and any(isinstance(target, ast.Name) and target.id == name for target in node.targets)] if scope else []
    if len(writes) != 1:
        return None
    if not isinstance(writes[0], ast.Dict):
        return writes[0]
    added = [(target.slice, node.value) for node in ast.walk(scope) if isinstance(node, ast.Assign)
             for target in node.targets if isinstance(target, ast.Subscript)
             and isinstance(target.value, ast.Name) and target.value.id == name]
    return ast.Dict(keys=[*writes[0].keys, *(key for key, _ in added)],
                    values=[*writes[0].values, *(value for _, value in added)])


class _Bind(ast.NodeTransformer):
    def __init__(self, values):
        self.values = values

    def visit_Name(self, node):
        return self.values.get(node.id) or node


def find_wrappers(sources):
    """``{(module, function): (metadata parameter, action expression)}``, helpers of helpers included."""
    wrappers = {}
    grew = True
    while grew:
        grew = False
        for module, call, function in sources.calls:
            key = (module, function.name) if function else None
            if key is None or key in wrappers or key == RECORD or sources.functions.get(key) is not function:
                continue
            meta, action = metadata(sources, wrappers, module, call)
            name = _passed_on(meta, function) if meta is not None else None
            if name:
                wrappers[key] = (name, action)
                grew = True
    return wrappers


def metadata(sources, wrappers, module, call):
    """``(meta expression, action expression)`` that this call writes, in the caller's own names."""
    target = sources.target(module, call)
    if target == RECORD:
        named = {item.arg: item.value for item in call.keywords}
        return named.get("meta"), named.get("action") or (call.args[1] if len(call.args) > 1 else None)
    if target not in wrappers:
        return None, None
    helper = sources.functions[target]
    name, action = wrappers[target]
    named = {node.id for node in ast.walk(action) if isinstance(node, ast.Name)} if action else set()
    given = {item: value for item in named if (value := _argument(call, helper, item)) is not None}
    return _argument(call, helper, name), _Bind(given).visit(copy.deepcopy(action)) if action else None


def literal_actions(sources, module, function, node, depth=0):
    """Every action name this expression can give, or an empty set when one of them cannot be read."""
    def read(child):
        return literal_actions(sources, module, function, child, depth + 1)

    if node is None or depth > 8:
        return set()
    if isinstance(node, ast.Constant):
        return {str(node.value)}
    if isinstance(node, ast.IfExp):
        left, right = read(node.body), read(node.orelse)
        return left | right if left and right else set()
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return {left + right for left in read(node.left) for right in read(node.right)}
    if isinstance(node, ast.FormattedValue):
        return read(node.value)
    if isinstance(node, ast.JoinedStr):
        names = {""}
        for part in node.values:
            names = {name + text for name in names for text in read(part)}
        return names
    if isinstance(node, ast.Name):
        value = _assigned(node.id, function)
        if value is not None:
            return read(value)
        source, attribute = sources.imports[module].get(node.id, (module, node.id))
        tree = sources.trees.get(source, (None, None))[1]
        body = ast.Module(body=[item for item in tree.body if isinstance(item, ast.Assign)], type_ignores=[]) if tree else None
        value = _assigned(attribute, body) if attribute else None
        return literal_actions(sources, source, None, value, depth + 1) if value is not None else set()
    return set()


def _spread(node, function):
    """``**`` entries written out: a literal, either side of a condition, or a local literal."""
    keys, values = [], []
    for key, value in zip(node.keys, node.values):
        if key is None and isinstance(value, ast.Name):
            value = _assigned(value.id, function) or value
        sides = [value.body, value.orelse] if key is None and isinstance(value, ast.IfExp) else [value]
        if key is None and all(isinstance(side, ast.Dict) for side in sides):
            for side in map(lambda item: _spread(item, function), sides):
                keys.extend(side.keys)
                values.extend(side.values)
        else:
            keys.append(key)
            values.append(value)
    return ast.Dict(keys=keys, values=values)


def wrapper_calls(trees, root):
    """Yield ``(path, call, action names, metadata expression)`` for each call that gives a helper its metadata."""
    sources = Sources(trees, root)
    wrappers = find_wrappers(sources)
    for module, call, function in sources.calls:
        if sources.target(module, call) not in wrappers:
            continue
        meta, action = metadata(sources, wrappers, module, call)
        if meta is None:
            continue
        if function and (module, function.name) in wrappers:
            passed = _passed_on(meta, function)
            if passed and not isinstance(meta, ast.Dict):
                continue  # it only hands on its caller's metadata, and that call is read by itself
            if passed:
                own = [(key, value) for key, value in zip(meta.keys, meta.values) if key is not None]
                meta = ast.Dict(keys=[key for key, _ in own], values=[value for _, value in own])
        if isinstance(meta, ast.Name):
            meta = _assigned(meta.id, function) or meta
        if isinstance(meta, ast.Dict):
            meta = _spread(meta, function)
        yield sources.trees[module][0], call, literal_actions(sources, module, function, action), meta
