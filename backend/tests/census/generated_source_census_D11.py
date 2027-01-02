"""Source facts for generated D11 contracts; unsupported syntax is a named gap.

No application function is executed to discover an oracle. Locations accompany
every missing fact, including unresolved and conditional persistence/audit calls.
"""
import ast
import inspect
import textwrap
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path


class SourceGap(AssertionError):
    """Missing source evidence, never a product defect or an exemption."""


def implementation(function):
    current = function
    while hasattr(current, "__wrapped__"):
        code = getattr(current, "__code__", None)
        if code is not None and "apps" in Path(code.co_filename).parts:
            raise SourceGap(f"{code.co_filename}:{code.co_firstlineno}: application decorator needs its own effect projection")
        current = current.__wrapped__
    return inspect.unwrap(current)


@dataclass(frozen=True)
class Site:
    function: object
    node: object
    parents: tuple

    @property
    def location(self):
        return f"{inspect.getsourcefile(self.function)}:{inspect.getsourcelines(self.function)[1] + self.node.lineno - 1}"

    def missing(self, fact):
        raise SourceGap(f"{self.location}: {fact}")


@lru_cache(maxsize=None)
def tree(function):
    function = implementation(function)
    try:
        parsed = ast.parse(textwrap.dedent(inspect.getsource(function)))
    except (OSError, TypeError) as error:
        raise SourceGap(f"{function}: inspectable owning implementation required") from error
    return next(node for node in parsed.body if isinstance(node, ast.FunctionDef))


def sites(function):
    function = implementation(function)

    def walk(node, parents):
        yield Site(function, node, parents)
        # Nested functions have a different execution boundary and are not
        # unconditional statements in the enclosing handler.
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)) and parents:
            return
        children = node.body if isinstance(node, ast.FunctionDef) and not parents else ast.iter_child_nodes(node)
        for child in children:
            yield from walk(child, (*parents, node))

    return tuple(walk(tree(function), ()))


def reference(node, namespace):
    if isinstance(node, ast.Name):
        return namespace.get(node.id)
    if isinstance(node, ast.Attribute):
        parent = reference(node.value, namespace)
        # Only modules/classes, never arbitrary application descriptors.
        if inspect.ismodule(parent) or inspect.isclass(parent):
            return getattr(parent, node.attr, None)
    return None


def namespace(function, cls):
    from tests.census.adapters.d07_source import bind_static_assignments, local_imports
    local = {**function.__globals__, **local_imports(function, tree(function)), "self": cls, "cls": cls}
    bind_static_assignments(tree(function), local)
    return local


def unconditional(site):
    # Exception handlers are not the admitted path. try/with themselves preserve
    # unconditional successful execution; conditional writes require a recipe.
    forbidden = (ast.If, ast.IfExp, ast.For, ast.AsyncFor, ast.While, ast.Match,
                 ast.ExceptHandler, ast.comprehension, ast.Lambda)
    return not any(isinstance(parent, forbidden) for parent in site.parents)


def literal(site, node, namespace):
    if isinstance(node, ast.Constant):
        return node.value
    value = reference(node, namespace)
    if isinstance(value, (str, int, bool)):
        return value
    site.missing(f"literal/registry constant required for {ast.unparse(node)}")


def keyword(site, name):
    return next((item.value for item in site.node.keywords if item.arg == name), None)


def assignment_name(site):
    for parent in reversed(site.parents):
        if isinstance(parent, ast.Assign) and len(parent.targets) == 1 and isinstance(parent.targets[0], ast.Name):
            return parent.targets[0].id
        if isinstance(parent, ast.stmt):
            break
    site.missing("mutation result must have one named target")


def graph(roots, cls):
    """Follow resolved owning helpers, stopping at canonical authority ports.

    A bounded graph is deliberately incomplete rather than silently pruned.
    Serializer/model methods are checked separately by the contract builder.
    """
    from apps.audit.services import record
    from apps.admin_api.permissions import require_action
    from apps.makerspaces.guards import require_feature, require_module, require_module_locked

    leaves = (record, require_action, require_module, require_module_locked, require_feature)
    pending, visited, result = [(root, (), (), {}) for root in roots], 0, []
    while pending:
        function, lineage, inherited, bound = pending.pop()
        function = implementation(function)
        if function in lineage:
            raise SourceGap(f"{function.__qualname__}: recursive owning helper needs a finite invocation proof")
        if visited == 96:
            raise SourceGap(f"{cls.__module__}.{cls.__name__}: owning helper graph exceeds 96 functions")
        visited += 1
        local = {**namespace(function, cls), **bound}
        for original in sites(function):
            site = Site(function, original.node, (*inherited, *original.parents))
            if not isinstance(site.node, ast.Call):
                continue
            target = reference(site.node.func, local)
            result.append((site, target, local))
            if any(target is port for port in leaves):  # identity: an unhashable validator instance is a valid target
                continue
            module = getattr(target, "__module__", None) or ""
            if module.startswith(("apps.accounts.", "apps.makerspaces.guards", "apps.makerspaces.platform")):
                continue  # RBAC/guard implementations are authoritative ports.
            if inspect.isfunction(target) and module.startswith("apps."):
                parameters = list(inspect.signature(target).parameters.values())
                if parameters and parameters[0].name in {"self", "cls"} and isinstance(site.node.func, ast.Attribute):
                    parameters = parameters[1:]
                bindings = {parameter.name: parameter.default for parameter in parameters
                            if parameter.default is not inspect.Parameter.empty}
                supplied = {parameter.name: node for parameter, node in zip(parameters, site.node.args)}
                supplied.update({item.arg: item.value for item in site.node.keywords if item.arg})
                for name, node in supplied.items():
                    value = node.value if isinstance(node, ast.Constant) else reference(node, local)
                    if isinstance(value, (str, int, bool)):
                        bindings[name] = value
                    else:
                        bindings.pop(name, None)
                pending.append((target, (*lineage, function), site.parents, bindings))
    return tuple(result)
