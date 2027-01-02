"""Version facts for the row-reference protocol; never use an event by analogy."""
import ast

from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter
from tests.census.source_census_D02 import dotted, imports, index


def bound_aggregate(operation, world, bindings):
    """Use the one addressed child, even if its version equals the parent's.

    Keep model identity with the value: two different aggregates at version 1
    are still ambiguous. Never infer an aggregate from an integer converter.
    """
    from tests.census.adapters.d02_bindings import selector_models
    cls = getattr(operation.callback, "cls", None)
    method = getattr(operation.callback, "actions", {}).get(operation.method.lower(), operation.method.lower())
    rows = {}
    for name, value in bindings.items():
        if name in {"pk", "event_id", "makerspace_id", "makerspace_pk", "makerspace_slug", "space_slug"}:
            continue
        models = selector_models(cls, method, name)
        named = world.objects.get(name.removesuffix("_id"))
        if (named is not None and hasattr(named, "version") and named.pk == value
                and (not models or type(named) in models)):
            rows[(named._meta.label, named.pk)] = named
            continue
        candidates = { (row._meta.label, row.pk): row for row in world.objects.values()
            if hasattr(row, "_meta") and hasattr(row, "version") and row.pk == value
            and (type(row) in models if models else world.objects.get(name.removesuffix("_id")) is row)}
        rows.update(candidates)
    if len(rows) > 1:
        # views_uploads.AssetCommandView compares `asset.version != expected_version` (asset_workflow.asset_command);
        # the team id in the URL only scopes the asset, so its version is not the one the body carries.
        from apps.events.submissions.views_uploads import AssetCommandView
        assets = {key: row for key, row in rows.items() if key[0] == "events.SubmissionAsset"}
        if isinstance(cls, type) and issubclass(cls, AssetCommandView) and len(assets) == 1:
            rows = assets
    if len(rows) > 1:
        raise UnsupportedAdapter(f"{operation.key}: multiple addressed versioned aggregates {sorted(rows)}")
    if rows:
        row = next(iter(rows.values()))
        row.refresh_from_db()
        return row.version
    return None


def explicit_version(function, event):
    """Read creation's inline zero or the exact locked Event version comparison.

    Some writers use the same guard as _zero inline. This is not permission to
    use the event's version for every child aggregate in its URL.
    """
    values = set()
    for node in ast.walk(function):
        if not isinstance(node, ast.Compare) or len(node.comparators) != 1 or len(node.ops) != 1:
            continue
        if not isinstance(node.ops[0], ast.NotEq):
            continue
        selected = node.left
        if not (isinstance(selected, ast.Subscript) and isinstance(selected.slice, ast.Constant)
                and selected.slice.value == "expected_version"):
            continue
        value = node.comparators[0]
        if isinstance(value, ast.Constant) and value.value == 0:
            values.add(0)
        elif (isinstance(value, ast.Call) and dotted(value.func) == "getattr" and len(value.args) in {2, 3}
              and isinstance(value.args[0], ast.Name) and value.args[0].id == "event"
              and isinstance(value.args[1], ast.Constant) and value.args[1].value == "version"):
            values.add(event.version)
    return values


def reference_version(operation, world, bindings):
    source = index()
    module, handler = source.handler(operation.view_key, operation.method.lower())
    local = imports(handler, module)
    targets = []
    # The outer HTTP handler calls a domain function with the selector kwargs.
    # Inspect that function, not sibling actions or an entire app's defaults.
    for statement in handler.body:
        for call in (node for node in ast.walk(statement) if isinstance(node, ast.Call)):
            target = source.resolve(module, dotted(call.func), local)
            node = source.symbols.get(target)
            if not isinstance(node, ast.FunctionDef):
                continue
            parameters = {kw.arg: kw.value.id for kw in call.keywords if isinstance(kw.value, ast.Name)}
            targets.append((source.module_for(target), node, parameters))
    versions = set()
    for target_module, function, parameters in targets:
        # `_zero(payload)` is an explicit creation-only guard in management
        # commands. Only select it when no optional child selector was supplied.
        calls = [node for node in ast.walk(function) if isinstance(node, ast.Call)]
        selectors = {name: bindings[value] for name, value in parameters.items()
                     if name.endswith("_id") and name != "event_id" and value in bindings}
        if not selectors and any(dotted(call.func) == "_zero" for call in calls):
            versions.add(0)
            continue
        if not selectors:
            versions.update(explicit_version(function, world.objects["event"]))
        from tests.census.adapters.d02_bindings import selector_models
        cls = getattr(operation.callback, "cls", None)
        method = getattr(operation.callback, "actions", {}).get(operation.method.lower(), operation.method.lower())
        for name, value in selectors.items():
            path_name = parameters[name]
            models = selector_models(cls, method, path_name)
            if len(models) != 1:
                continue
            model = next(iter(models))
            if not any(field.name == "version" for field in model._meta.fields):
                continue
            row = model.objects.get(pk=value)
            # The fixture row must already be part of this exact world.
            if not any(isinstance(obj, model) and obj.pk == row.pk for obj in world.objects.values()):
                continue
            versions.add(row.version)
    if len(versions) != 1:
        raise UnsupportedAdapter(f"{operation.key}: need one code-derived aggregate version, found {len(versions)}")
    return versions.pop()
