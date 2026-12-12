"""Small read-only expression grammar for controller context and save kwargs."""
import ast

from tests.census.adapters.d07_models import model_reference
from tests.census.generated_source_census_D11 import namespace, tree


def source_value(plan, site, node, world, context, target=None, seen=frozenset()):
    from apps.makerspaces.models import Makerspace

    local = namespace(site.function, type(context["view"]))
    assignments = {left.id: assignment.value for assignment in ast.walk(tree(site.function))
                   if isinstance(assignment, ast.Assign) for left in assignment.targets if isinstance(left, ast.Name)}

    def value(child, lineage=seen):
        return source_value(plan, site, child, world, context, target, lineage)

    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Dict):
        if any(key is None for key in node.keys):
            site.missing("expanded serializer context needs a source projection")
        return {value(key): value(item) for key, item in zip(node.keys, node.values)}
    if isinstance(node, ast.Name):
        if node.id == "request":
            return context["request"]
        if node.id == plan.target and target is not None:
            return target
        if node.id in assignments and node.id not in seen:
            return value(assignments[node.id], seen | {node.id})
        if node.id in context["view"].kwargs:
            return context["view"].kwargs[node.id]
    if isinstance(node, ast.Attribute) and ast.unparse(node) == "self.request":
        return context["request"]
    if isinstance(node, ast.Attribute) and node.attr == "user" and ast.unparse(node.value) in {"request", "self.request"}:
        return world.actor
    if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant):
        base, key = ast.unparse(node.value), node.slice.value
        if base == "self.kwargs":
            return context["view"].kwargs[key]
        if base in {"serializer.context", "payload.context"}:
            return context[key]
    if isinstance(node, ast.Attribute) and node.attr in {"pk", "id", "makerspace", "makerspace_id"}:
        return getattr(value(node.value), node.attr)
    if model_reference(node, local, assignments) is Makerspace:
        return world.space
    site.missing(f"{ast.unparse(node)} has no proven constant, request, target or scope binding")
