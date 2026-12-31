"""Where a client comes from when the call site does not say: a factory, a parameter or `functools.partial`.

This is a second reading of one module, used only for calls the first reading did not classify, so it can add
sites and never changes or loses one. A value is a list of possible dotted names ("httpx.Client()"); where
several classify, the last one wins (the `else` branch of a conditional, which is the normal path).

* factory: `f(...)` stands for what `f` returns, followed into the `apps` module that defines it;
* parameter: what callers in the same module pass in, a client or a client function (`requests.post`);
* partial: `partial(requests.request, ...)` is the call, counted where it is built.

Not followed: a client kept on `self`, or passed in only from another module.
"""
import ast
from functools import lru_cache
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
DEPTH = 5
NETWORK = ("requests.", "httpx.", "urllib.request.")


class Module:
    def __init__(self, tree, package):
        self.tree, self.imports = tree, {}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    name = alias.asname or alias.name.split(".")[0]
                    self.imports[name] = alias.name if alias.asname else name
            elif isinstance(node, ast.ImportFrom):
                base = package.split(".")[:len(package.split(".")) - node.level + 1] if node.level else []
                source = ".".join([*base, *([node.module] if node.module else [])])
                for alias in node.names:
                    self.imports[alias.asname or alias.name] = f"{source}.{alias.name}"
        self.functions = {node.name: node for node in tree.body if isinstance(node, FUNCTIONS)}


@lru_cache(maxsize=None)
def load(dotted_module):
    base = BACKEND.joinpath(*dotted_module.split("."))
    for path, package in ((base.with_suffix(".py"), dotted_module.rpartition(".")[0]),
                          (base / "__init__.py", dotted_module)):
        if path.is_file():
            return Module(ast.parse(path.read_text(encoding="utf-8-sig")), package)
    return None


def factory(module, name, depth):
    """What calling `name` gives back, or nothing when it is not a function we can read."""
    owner, function = module, module.functions.get(name)
    if function is None and name.startswith("apps."):
        source, _, short = name.rpartition(".")
        owner = load(source)
        if owner is None:
            return []
        if short not in owner.functions:  # a re-export barrel
            target = owner.imports.get(short, "")
            return factory(owner, target, depth - 1) if depth and target != name else []
        function = owner.functions[short]
    if function is None or not depth:
        return []
    reader = Reader(owner, depth=depth - 1)
    reader.visit(function)
    return [value for value in reader.returns if "?" not in value
            and (value.endswith(("()", ".v1", ".v2")) or value == "stripe" or value in owner.imports.values())]


class Reader(ast.NodeVisitor):
    """Follows names through one module (or one factory body)."""

    def __init__(self, module, *, depth=DEPTH, passed=None):
        self.module, self.depth = module, depth
        self.names, self.returns, self.passed = {}, [], passed if passed is not None else {}

    def values(self, node):
        if isinstance(node, ast.Name):
            return self.names.get(node.id) or [self.module.imports.get(node.id, node.id)]
        if isinstance(node, ast.Attribute):
            return [f"{value}.{node.attr}" for value in self.values(node.value)]
        if isinstance(node, ast.IfExp):
            return self.values(node.body) + self.values(node.orelse)
        if isinstance(node, ast.BoolOp):
            return [value for part in node.values for value in self.values(part)]
        if not isinstance(node, ast.Call):
            return []
        result = []
        for callee in self.values(node.func):
            if callee == "importlib.import_module" and node.args and isinstance(node.args[0], ast.Constant):
                result.append(node.args[0].value)
            elif callee == "contextlib.nullcontext" and node.args:
                result += self.values(node.args[0])
            elif callee != "functools.partial":
                result += factory(self.module, callee, self.depth) or [f"{callee}()"]
        return list(dict.fromkeys(result))[-4:]

    def _bind(self, target, value):
        if isinstance(target, ast.Name) and value is not None:
            found = [item for item in self.values(value) if len(item) < 200]
            # "?" marks a local value of unknown origin, so it is not read as the module of the same name.
            self.names[target.id] = found or ["?"]

    def visit_Assign(self, node):
        for target in node.targets:
            self._bind(target, node.value)
        self.generic_visit(node)

    def visit_AnnAssign(self, node):
        self._bind(node.target, node.value)
        self.generic_visit(node)

    def visit_With(self, node):
        for item in node.items:
            self._bind(item.optional_vars, item.context_expr)
        self.generic_visit(node)

    visit_AsyncWith = visit_With

    def visit_Return(self, node):
        if node.value is not None:
            self.returns += self.values(node.value)
        self.generic_visit(node)

    def visit_FunctionDef(self, node):
        previous = self.names.copy()
        for argument in (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs):
            self.names.pop(argument.arg, None)
            if self.passed.get((node.name, argument.arg)):
                self.names[argument.arg] = self.passed[(node.name, argument.arg)]
        self.generic_visit(node)
        self.names = previous

    visit_AsyncFunctionDef = visit_FunctionDef


class Callers(Reader):
    """Records what each function of this module is handed by the others."""

    def visit_Call(self, node):
        function = self.module.functions.get(node.func.id) if isinstance(node.func, ast.Name) else None
        if function is not None:
            positional = [arg.arg for arg in (*function.args.posonlyargs, *function.args.args)]
            given = [*zip(positional, node.args), *((word.arg, word.value) for word in node.keywords if word.arg)]
            for parameter, value in given:
                found = [item for item in self.values(value)
                         if item.endswith(("()", ".v1", ".v2")) or "()." in item or item.startswith(NETWORK)]
                if found:  # every caller counts: two may pass different functions
                    before = self.passed.get((function.name, parameter), [])
                    self.passed[(function.name, parameter)] = list(dict.fromkeys([*before, *found]))
        self.generic_visit(node)


def candidates(tree, path):
    """`{id(call node): [possible callee names]}` for one parsed module."""
    module = Module(tree, path.removesuffix(".py").replace("/", ".").rpartition(".")[0])
    passed = {}
    for _ in range(2):  # a client handed through two functions
        Callers(module, passed=passed).visit(tree)
    found = {}

    class Calls(Reader):
        def visit_Call(self, node):
            names = self.values(node.func)
            if "functools.partial" in names and node.args:
                names = self.values(node.args[0])
            found[id(node)] = names
            self.generic_visit(node)

    Calls(module, passed=passed).visit(tree)
    return found
