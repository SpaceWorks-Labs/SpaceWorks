"""Follow every error that says something personal from where it is raised to whoever could read it.

No list of functions is kept here. A function that raises such an error about one of its parameters is a check; a
function that hands its own parameter to a check is a check itself. Where a call passes somebody else (the member of a
row, a looked-up account) and no mask stands around it, the reader would learn that person's reason: a finding.
The signed-in person, or whatever is passed on as `actor`, reads only about themself.
"""
import ast
from dataclasses import dataclass, field

MASKS = {"private_refusals", "refusals_about", "refusals_in_team"}
MARK = "about_person"
ACTING = ("actor", "viewer", "request_user")
PERSONS = {"user", "member", "holder", "borrower", "account", "person", "requester", "guest", "owner", "supervisee",
           "sponsor", "recipient", "subject_user", *ACTING}
STANDING = {"access_status", "MakerspaceMembership"}  # a refusal that depends on these says something personal
SELF, OTHER = "self", "other"


def _is_person(name):
    return isinstance(name, str) and name.removesuffix("_id") in PERSONS


@dataclass
class Function:
    file: str
    name: str
    node: ast.AST
    module: str
    outer: "Function | None"
    owner: str
    imports: dict = field(default_factory=dict)

    @property
    def params(self):
        a = self.node.args
        return [arg.arg for arg in (*a.posonlyargs, *a.args, *a.kwonlyargs)]


class Scan:
    def __init__(self, apps, personal_errors):
        self.errors, self.functions, self.modules = set(personal_errors), [], {}
        for path in sorted(apps.rglob("*.py")):
            name = path.relative_to(apps).as_posix()
            if "/migrations/" in name or "/management/" in name:  # commands answer an operator
                continue
            module = "apps." + name[:-3].replace("/", ".").removesuffix(".__init__")
            package = module if name.endswith("__init__.py") else module.rpartition(".")[0]
            self.modules[module] = {"defs": {}, "imports": {}, "package": package}
            self._collect(ast.parse(path.read_text(encoding="utf-8")), name, module, None, "")
        self.methods = {}
        for function in self.functions:
            if function.owner and len(function.node.body) and not _is_stub(function.node):
                self.methods.setdefault(function.name, []).append(function)
        self.sites = []  # (caller, call, covered, target): what every function calls, resolved once
        for function in self.functions:
            for call, covered in _calls(function.node, self.errors):
                target = self.resolve(function, call.func)
                if target is not None:
                    self.sites.append((function, call, covered, target))
        self.checks, self.found, self.known = self._raising(), {}, {}
        while self._follow():
            pass
        self.findings = {(f.file, f.name, called, about) for f, called, about in self.found.values()
                         if not self._answered_by_callers(f)}

    def _answered_by_callers(self, function, seen=()):
        """Every caller masks it, or its own callers do."""
        calls = [(caller, covered) for caller, _, covered, target in self.sites if target is function]
        return bool(calls) and id(function) not in seen and all(
            covered or self._answered_by_callers(caller, (*seen, id(function))) for caller, covered in calls)

    def unrecognised(self):
        """Refusals for somebody's account standing or membership that a mask around them would let through: not a
        personal error and not marked with `about_person`."""
        reached, waiting, found = set(), [], set()
        for caller, call, _, target in self.sites:
            blocks = [block for block in _own(caller.node) if isinstance(block, ast.With) and _masking(block)]
            if any(node is call for block in blocks for part in block.body for node in ast.walk(part)):
                waiting.append(target)
        while waiting:
            function = waiting.pop()
            if id(function) in reached or not any(map(_is_person, function.params)):
                continue
            reached.add(id(function))
            waiting += [target for caller, _, _, target in self.sites if caller is function]
            for node in _own(function.node):
                if isinstance(node, ast.If) and any(_name(part) in STANDING for part in ast.walk(node.test)):
                    if any(self._refuses(part) for part in _own(ast.Module(node.body, []))):
                        found.add((function.file, function.name))
        return found

    def _refuses(self, node):
        if isinstance(node, ast.Raise):
            return not self._personal(node)
        return isinstance(node, ast.Expr) and isinstance(node.value, ast.Call) and _name(node.value.func) == "fail"

    def _collect(self, node, file, module, outer, owner):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                function = Function(file, child.name, child, module, outer, owner)
                self.functions.append(function)
                if outer is None and not owner:
                    self.modules[module]["defs"][child.name] = function
                elif outer is not None:
                    outer.imports.setdefault("def " + child.name, function)
                self._collect(child, file, module, function, owner)
            elif isinstance(child, ast.ClassDef):
                if self.errors & {_name(base) for base in child.bases}:
                    self.errors.add(child.name)
                self._collect(child, file, module, outer, child.name)
            else:
                if isinstance(child, (ast.Import, ast.ImportFrom)):
                    table = outer.imports if outer else self.modules[module]["imports"]
                    self._import(child, module, table)
                self._collect(child, file, module, outer, owner)

    def _import(self, node, module, table):
        if isinstance(node, ast.Import):
            table.update({alias.asname or alias.name: (alias.name, None) for alias in node.names})
            return
        base = node.module or ""
        if node.level:
            package = self.modules[module]["package"].split(".")
            base = ".".join(package[:len(package) - node.level + 1] + ([base] if base else []))
        table.update({alias.asname or alias.name: (base, alias.name) for alias in node.names})

    def _lookup(self, module, name, depth=0):
        found = self.modules.get(module)
        if found is None or depth > 6:
            return None
        if name in found["defs"]:
            return found["defs"][name]
        source = found["imports"].get(name)
        return self._lookup(*source, depth + 1) if source and source[1] else None

    def resolve(self, function, called):
        """The function a call expression names, through imports, aliases, barrels, modules and methods."""
        if isinstance(called, ast.Name):
            scope = function
            while scope is not None:
                if "def " + called.id in scope.imports:
                    return scope.imports["def " + called.id]
                if called.id in scope.imports:
                    module, name = scope.imports[called.id]
                    return self._lookup(module, name) if name else None
                scope = scope.outer
            return self._lookup(function.module, called.id)
        if not isinstance(called, ast.Attribute):
            return None
        if isinstance(called.value, ast.Name):
            scope, source = function, None
            while scope is not None and source is None:
                source, scope = scope.imports.get(called.value.id), scope.outer
            source = source or self.modules[function.module]["imports"].get(called.value.id)
            if source:
                module = f"{source[0]}.{source[1]}" if source[1] else source[0]
                return self._lookup(module, called.attr)
        same = self.methods.get(called.attr, [])
        return same[0] if len(same) == 1 else None

    def _raising(self):
        checks = {}
        for function in self.functions:
            if any(self._personal(node) for node in _own(function.node)):
                persons = [p for p in function.params if _is_person(p)]
                others = [p for p in persons if p.removesuffix("_id") not in ACTING]
                if persons:
                    checks[id(function)] = set(others or persons)
        return checks

    def _personal(self, node):
        if isinstance(node, ast.Raise) and node.exc is not None:
            raised = node.exc.func if isinstance(node.exc, ast.Call) else node.exc
            return _name(raised) in self.errors | {MARK}
        return False

    def _follow(self):
        """One step outwards; True while something new was learnt."""
        before = len(self.known)
        for function, call, covered, target in self.sites:
            if covered or id(target) not in self.checks:
                continue
            for param in tuple(self.checks[id(target)]):
                key = (id(call), param)
                if key in self.known:
                    continue
                argument = _argument(target, call, param)
                kind = self.known[key] = self._about(function, argument) if argument is not None else SELF
                if kind == OTHER:
                    self.found[key] = (function, target.name, ast.unparse(argument))
                elif kind != SELF:
                    self.checks.setdefault(id(kind[0]), set()).add(kind[1])
        return before != len(self.known)

    def _about(self, function, node, seen=()):
        """SELF, OTHER, or (function, parameter) when the person came in from outside."""
        if isinstance(node, ast.Constant):
            return SELF
        text = ast.unparse(node)
        if isinstance(node, ast.Attribute):
            if text.endswith("request.user") or node.attr.removesuffix("_id") in ACTING:
                return SELF
            if node.attr in ("pk", "id"):
                return self._about(function, node.value, seen)
            return OTHER
        if isinstance(node, ast.Name):
            scope = function
            while scope is not None:
                values = [value for value in _values(scope.node, node.id) if (id(value)) not in seen]
                if values:
                    kinds = [self._about(scope, value, (*seen, id(value))) for value in values]
                    return next((kind for kind in kinds if kind == OTHER), kinds[0])
                if node.id in scope.params:
                    return scope, node.id
                scope = scope.outer
            return OTHER
        if isinstance(node, (ast.Call, ast.Subscript)):
            # `values["actor"]`, `values.get("member")`; and in a view `_member(request)` is the signed-in person.
            keys = [child.value for child in ast.walk(node) if isinstance(child, ast.Constant) and _is_person(child.value)]
            if keys:
                return SELF if keys[0].removesuffix("_id") in ACTING else OTHER
            if isinstance(node, ast.Call) and "views" in function.file and [ast.unparse(a) for a in node.args] == ["request"]:
                return SELF
        if isinstance(node, (ast.Call, ast.IfExp, ast.BoolOp, ast.Subscript)):
            named = [child for child in ast.walk(node) if "request.user" in ast.unparse(child)[-12:]
                     or isinstance(child, ast.Name) and _is_person(child.id)]
            if not named:
                return OTHER
            kinds = [self._about(function, child, seen) if isinstance(child, ast.Name) else SELF for child in named]
            return next((kind for kind in kinds if kind not in (SELF, OTHER)
                         and kind[1].removesuffix("_id") not in ACTING), kinds[0])
        return OTHER


def _masking(block):
    return any(_name(getattr(item.context_expr, "func", None)) in MASKS for item in block.items)


def _name(node):
    return node.id if isinstance(node, ast.Name) else node.attr if isinstance(node, ast.Attribute) else ""


def _is_stub(node):
    return all(isinstance(part, ast.Expr) and isinstance(part.value, ast.Constant) for part in node.body)


def _own(node):
    """The nodes of a function without those of the functions inside it."""
    for child in ast.iter_child_nodes(node):
        if not isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            yield child
            yield from _own(child)


def _values(node, name):
    for child in _own(node):
        if isinstance(child, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in child.targets):
            yield child.value
        elif isinstance(child, ast.Assign) and any(isinstance(t, ast.Tuple) for t in child.targets):
            target = child.targets[0]
            for index, item in enumerate(target.elts if isinstance(target, ast.Tuple) else ()):
                if isinstance(item, ast.Name) and item.id == name:
                    paired = isinstance(child.value, ast.Tuple) and len(child.value.elts) == len(target.elts)
                    yield child.value.elts[index] if paired else child.value
        elif isinstance(child, (ast.For, ast.comprehension)) and isinstance(child.target, ast.Name) \
                and child.target.id == name:
            yield ast.Attribute(value=child.iter, attr="each", ctx=ast.Load())
        elif isinstance(child, ast.NamedExpr) and child.target.id == name:
            yield child.value


def _calls(node, errors, covered=False):
    """(call, covered): covered means masked, or refused without telling anybody."""
    for child in ast.iter_child_nodes(node):
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        inside = covered
        if isinstance(child, ast.With) and _masking(child):
            inside = True
        if isinstance(child, ast.Call):
            yield child, covered
        if isinstance(child, ast.Try) and any(_swallows(handler, errors) for handler in child.handlers):
            for part in child.body:
                yield from _calls(ast.Module(body=[part], type_ignores=[]), errors, True)
            for part in (*child.handlers, *child.orelse, *child.finalbody):
                yield from _calls(ast.Module(body=[part], type_ignores=[]), errors, covered)
            continue
        yield from _calls(child, errors, inside)


def _swallows(handler, errors):
    caught = {_name(node) for node in ast.walk(handler.type)} if handler.type else {"Exception"}
    return bool(caught & (errors | {"Exception", "APIException"})) and not any(
        isinstance(node, ast.Raise) for node in ast.walk(handler))


def _argument(function, call, param):
    for keyword in call.keywords:
        if keyword.arg == param:
            return keyword.value
    names = function.params
    index = names.index(param) - (1 if function.owner and names[:1] in (["self"], ["cls"]) else 0)
    return call.args[index] if 0 <= index < len(call.args) else None
