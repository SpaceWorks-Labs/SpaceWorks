"""Which source kinds the code gives to a notice, read from the source: `sent_kinds()` for the guard on written_for."""
import ast
from functools import lru_cache
from pathlib import Path

from django.conf import settings

ROOT = Path(settings.BASE_DIR)
#: The functions that store an envelope, with the argument that names the source kind.
DOORS = {("apps.integrations.notification_outbox", "emit"): "source_kind",
         ("apps.operations.notifications_p2", "fanout"): "source_kind",
         ("apps.hardware_requests.notifications_p2", "fanout"): "kind"}


class Module:
    def __init__(self, name, text, package):
        self.name, self.package = name, package
        self.values, self.imported, self.functions, self.calls = {}, {}, {}, []
        tree = ast.parse(text)
        for node in tree.body:
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    pairs = (zip(target.elts, node.value.elts) if isinstance(target, ast.Tuple)
                             and isinstance(node.value, ast.Tuple) else [(target, node.value)])
                    self.values.update({name.id: value for name, value in pairs if isinstance(name, ast.Name)})
        self._visit(tree, None)

    def _visit(self, node, function):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            self.functions.setdefault(node.name, node)
            function = node
        elif isinstance(node, ast.Call):
            self.calls.append((node, function))
        elif isinstance(node, ast.ImportFrom):
            base = self.package.split(".")
            base = base[:len(base) - node.level + 1] if node.level else []
            source = ".".join([*base, *([node.module] if node.module else [])])
            self.imported.update({name.asname or name.name: (source, name.name) for name in node.names})
        for child in ast.iter_child_nodes(node):
            self._visit(child, function)

    def target(self, call):
        name = call.func
        if isinstance(name, ast.Attribute) and isinstance(name.value, ast.Name):
            source = self.imported.get(name.value.id)
            return (".".join(source), name.attr) if source else None
        if not isinstance(name, ast.Name):
            return None
        return self.imported.get(name.id) or ((self.name, name.id) if name.id in self.functions else None)


class Modules(dict):
    """Every module's text; one is parsed only when a call or a constant in it is needed."""

    def __init__(self):
        super().__init__()
        self.texts, self.packages = {}, {}
        for path in (ROOT / "apps").rglob("*.py"):
            if "migrations" in path.parts:
                continue
            parts = path.relative_to(ROOT).with_suffix("").parts
            name = ".".join(parts[:-1] if parts[-1] == "__init__" else parts)
            self.texts[name] = path.read_text(encoding="utf-8")
            self.packages[name] = ".".join(parts[:-1])

    def __missing__(self, name):
        self[name] = Module(name, self.texts[name], self.packages[name]) if name in self.texts else None
        return self[name]

    def that_may_call(self, source, function):
        last = source.rsplit(".", 1)[-1]
        return [self[name] for name, text in self.texts.items()
                if function in text and (name == source or last in text)]


def _read(modules, module, function, node):
    """(kinds, parameters): what an expression can be. A parameter is followed to its callers."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return {node.value}, set()
    several = [node.body, node.orelse] if isinstance(node, ast.IfExp) else []
    if isinstance(node, ast.Name):
        if function is not None:
            args = function.args
            if node.id in {arg.arg for arg in (*args.posonlyargs, *args.args, *args.kwonlyargs)}:
                return set(), {(module.name, function.name, node.id)}
            several = [one.value for one in ast.walk(function) if isinstance(one, ast.Assign)
                       and any(isinstance(target, ast.Name) and target.id == node.id for target in one.targets)]
        if not several and node.id in module.values:
            return _read(modules, module, None, module.values[node.id])
        if not several and node.id in module.imported:
            source, name = module.imported[node.id]
            if modules[source] is not None:
                return _read(modules, modules[source], None, ast.Name(name, lineno=node.lineno))
    if several:
        found = [_read(modules, module, function, one) for one in several]
        return set().union(*(one[0] for one in found)), set().union(*(one[1] for one in found))
    raise AssertionError(f"{module.name}:{node.lineno}: the kind of this notice cannot be read from the code")


def _nothing(node):
    return node is None or isinstance(node, ast.Constant) and node.value is None


@lru_cache(maxsize=1)
def sent_kinds():
    """{(kind, own)} of every notice any code sends; ``own`` when the call can reach a person as themselves."""
    modules, found, seen = Modules(), set(), set()
    waiting = [(*door, argument, False) for door, argument in DOORS.items()]
    while waiting:
        entry = waiting.pop()
        if entry in seen:
            continue
        seen.add(entry)
        source, name, argument, already_own = entry
        definition = modules[source].functions[name].args
        positional = [arg.arg for arg in (*definition.posonlyargs, *definition.args)]
        for module in modules.that_may_call(source, name):
            for call, function in module.calls:
                if module.target(call) != (source, name):
                    continue
                if function is not None and (module.name, function.name) in DOORS:
                    continue  # one door through another: the callers of that one are read
                given = {**dict(zip(positional, call.args)), **{word.arg: word.value for word in call.keywords}}
                audience = given.get("audience")
                own = (already_own or not _nothing(given.get("owner")) or audience is not None
                       and not (isinstance(audience, ast.Constant) and audience.value == "staff"))
                if argument not in given:
                    raise AssertionError(f"{module.name}:{call.lineno}: this notice names no source kind")
                kinds, parameters = _read(modules, module, function, given[argument])
                found |= {(kind, own) for kind in kinds}
                waiting += [(*parameter, own) for parameter in parameters]
    return found
