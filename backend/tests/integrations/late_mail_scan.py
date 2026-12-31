"""Reads the event of every mail the code writes (pure AST, so a sample source can be checked too).

A call hands its event on as a literal, a module constant, or through a helper whose own parameter it is;
the helper's callers are then read the same way. Anything else is reported as unreadable.
"""
import ast
from collections import Counter

# The mail writers themselves. ``queue`` is a common name, so it counts only when it passes ``event=``.
WRITERS = ("dispatch_email", "direct_mail_unless_routed", "queue")


def _module_of(node, module):
    if not node.level:
        return node.module or ""
    base = module.split(".")[:-node.level]
    return ".".join(base + ([node.module] if node.module else []))


class _Module:
    def __init__(self, name, text):
        self.name, tree = name, ast.parse(text)
        self.imports, self.constants, self.functions, self.calls = {}, {}, {}, []
        for node in tree.body:
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant):
                self.constants.update({t.id: node.value.value for t in node.targets if isinstance(t, ast.Name)})
        self._walk(tree, None)

    def _walk(self, node, function):
        for child in ast.iter_child_nodes(node):
            inner = function
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                inner = child
                self.functions[child.name] = child
            elif isinstance(child, ast.ImportFrom):
                for alias in child.names:
                    self.imports[alias.asname or alias.name] = (_module_of(child, self.name), alias.name)
            elif isinstance(child, ast.Call):
                self.calls.append((child, function))
            self._walk(child, inner)


def _origin(modules, module, name):
    """Where ``name`` used in ``module`` is defined, through re-exports."""
    seen = set()
    while (module, name) not in seen:
        seen.add((module, name))
        found = modules.get(module)
        if found is None or name in found.functions or name in found.constants or name not in found.imports:
            break
        module, name = found.imports[name]
    return module, name


def _called(modules, module, call):
    func = call.func
    if isinstance(func, ast.Name):
        return func.id, _origin(modules, module.name, func.id)
    if isinstance(func, ast.Attribute):
        base = module.imports.get(getattr(func.value, "id", ""))
        target = _origin(modules, f"{base[0]}.{base[1]}", func.attr) if base else None
        return func.attr, target
    return "", None


def _values(modules, module, expr):
    """The strings ``expr`` can be, or None when the code does not show them."""
    if isinstance(expr, ast.Constant) and isinstance(expr.value, str):
        return {expr.value}
    if isinstance(expr, ast.Name):
        home, name = _origin(modules, module.name, expr.id)
        value = modules[home].constants.get(name) if home in modules else None
        return {value} if isinstance(value, str) else None
    branches = (expr.values if isinstance(expr, ast.BoolOp)
                else [expr.body, expr.orelse] if isinstance(expr, ast.IfExp) else None)
    if not branches:
        return None
    found = [_values(modules, module, branch) for branch in branches]
    return None if None in found else set().union(*found)


def _parameters(function):
    args = function.args
    return [a.arg for a in args.posonlyargs + args.args], [a.arg for a in args.kwonlyargs]


def scan(sources):
    """``sources``: module name -> text. Returns (event names, unreadable calls per (module, function))."""
    modules = {name: _Module(name, text) for name, text in sources.items()}
    helpers, events, unreadable = {}, set(), {}  # id(call) -> site
    while True:
        known = len(helpers)
        for module in modules.values():
            for call, function in module.calls:
                name, target = _called(modules, module, call)
                # ``dict(to_email=..., event=...)`` is a mail on its way to ``dispatch_email(**values)``.
                built = name == "dict" and any(k.arg == "to_email" for k in call.keywords)
                if target not in helpers and name not in WRITERS and not built:
                    continue
                wanted = helpers[target][0] if target in helpers else "event"
                expr = next((k.value for k in call.keywords if k.arg == wanted), None)
                spread = any(k.arg is None for k in call.keywords)  # ``**values`` hides its event
                if target in helpers:
                    _, position, default = helpers[target]
                    starred = any(isinstance(a, ast.Starred) for a in call.args)  # positions unknown
                    if expr is None and not starred and position is not None and position < len(call.args):
                        expr = call.args[position]
                    elif expr is None and not spread:
                        expr = default
                elif expr is None and name == "queue" and not spread:
                    continue
                values = None if expr is None else _values(modules, module, expr)
                here = (module.name, function.name if function else "<module>")
                if values is not None:
                    events |= values
                    continue
                positional, keyword = _parameters(function) if function else ([], [])
                passed = getattr(expr, "id", None)
                if passed in positional + keyword:  # a helper: read what its callers pass
                    helpers.setdefault((module.name, function.name), _slot(function, passed))
                else:
                    unreadable[id(call)] = here
        if len(helpers) == known:
            return events - {""}, Counter(unreadable.values())


def _slot(function, parameter):
    """(name, position in a call, default) of the helper's event parameter."""
    positional, keyword = _parameters(function)
    args = function.args
    if parameter in positional:
        index = positional.index(parameter)
        first = len(positional) - len(args.defaults)
        return parameter, index, args.defaults[index - first] if index >= first else None
    return parameter, None, args.kw_defaults[keyword.index(parameter)]
