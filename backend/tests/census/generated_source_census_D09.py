"""D09 identity-safe traversal over D11's unchanged source primitives.

Callable validators can be unhashable or overload equality. Authority ports are
function identities. This scoped graph preserves traversal, lineage and bounds;
D11 remains untouched. A parity guard detects upstream traversal changes.
"""
import ast
import inspect

from tests.census.generated_recursion_census_D09 import finite_recursion
from tests.census.generated_reviews_census_D09 import graph_bound, implementation
from tests.census.generated_source_census_D11 import Site, SourceGap, namespace, reference, sites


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
            if not finite_recursion(function):
                raise SourceGap(f"{function.__qualname__}: recursive owning helper needs a finite invocation proof")
            continue  # reviewed finite recursion: the outer invocation already recorded every site
        if visited >= graph_bound(cls):
            raise SourceGap(f"{cls.__module__}.{cls.__name__}: owning helper graph exceeds {graph_bound(cls)} functions")
        visited += 1
        local = {**namespace(function, cls), **bound}
        for original in sites(function):
            site = Site(function, original.node, (*inherited, *original.parents))
            if not isinstance(site.node, ast.Call):
                continue
            target = reference(site.node.func, local)
            result.append((site, target, local))
            if any(target is port for port in leaves):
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

