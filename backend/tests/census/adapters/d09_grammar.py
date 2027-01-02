"""Local JSON references/intersections; validation always keeps the full grammar.

This constructs witnesses, not signatures, current revisions or business facts.
Remote references are rejected before jsonschema can attempt network access.
"""
from copy import deepcopy
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR

from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter


def local_schema(schema, *, root=None, stack=(), path="$"):
    root = schema if root is None else root
    if isinstance(schema, list):
        return [local_schema(item, root=root, stack=stack, path=path) for item in schema]
    if not isinstance(schema, dict):
        return schema
    if "$ref" not in schema:
        if "$id" in schema:
            raise UnsupportedAdapter(f"{path}: scoped JSON $id needs a base-aware local resolver")
        result = deepcopy(schema)
        for key in ("$defs", "definitions"):
            result.pop(key, None)
        for key in ("properties", "patternProperties", "dependentSchemas", "dependencies"):
            if key in schema:
                result[key] = {name: local_schema(value, root=root, stack=stack, path=path + "." + name)
                               for name, value in schema[key].items()}
        for key in ("allOf", "oneOf", "anyOf", "items", "additionalItems", "additionalProperties",
                    "contains", "not", "if", "then", "else", "propertyNames"):
            if key in schema:
                result[key] = local_schema(schema[key], root=root, stack=stack, path=path + "." + key)
        return result
    ref = schema["$ref"]
    if not isinstance(ref, str) or not ref.startswith("#/"):
        raise UnsupportedAdapter(f"{path}: external JSON reference {ref!r} needs a supplied local schema")
    if ref in stack:
        raise UnsupportedAdapter(f"{path}: recursive JSON reference {ref} needs a bounded domain fixture")
    target = root
    try:
        for part in ref[2:].split("/"):
            target = target[part.replace("~1", "/").replace("~0", "~")]
    except (KeyError, TypeError) as error:
        raise UnsupportedAdapter(f"{path}: unresolved local JSON reference {ref}") from error
    resolved = local_schema(target, root=root, stack=(*stack, ref), path=path + "->" + ref)
    # Draft 7 ignores siblings of $ref. Do not invent stronger sibling semantics.
    return resolved


def intersect(schema, path):
    """Merge only compatible object declarations; final allOf still validates."""
    branches = [schema] + schema.get("allOf", [])
    properties, required, minimum = {}, [], 0
    for branch in branches:
        if branch is schema and not {"type", "properties", "required", "minProperties"} & branch.keys():
            continue
        if "allOf" in branch and branch is not schema:
            branch = intersect(branch, path)
        if branch.get("type", "object" if "properties" in branch else None) != "object":
            raise UnsupportedAdapter(f"{path}: nonobject allOf needs an intersection witness")
        minimum = max(minimum, branch.get("minProperties", 0))
        for name in branch.get("required", []):
            if name not in required:
                required.append(name)
        for name, child in branch.get("properties", {}).items():
            if name in properties and properties[name] != child:
                raise UnsupportedAdapter(f"{path}.{name}: conflicting allOf property needs an intersection witness")
            properties[name] = deepcopy(child)
    return {"type": "object", "properties": properties, "required": required, "minProperties": minimum}


def numbers(schema):
    """Try both declared bounds and zero, including negative-only intervals."""
    step = Decimal(str(schema.get("multipleOf", 1)))
    if step <= 0:
        raise UnsupportedAdapter("JSON multipleOf must be positive")
    low, high = schema.get("minimum"), schema.get("maximum")
    exclusive_low, exclusive_high = schema.get("exclusiveMinimum"), schema.get("exclusiveMaximum")
    if type(exclusive_low) in {int, float}:
        low = exclusive_low if low is None else max(low, exclusive_low)
    if type(exclusive_high) in {int, float}:
        high = exclusive_high if high is None else min(high, exclusive_high)
    seeds = [Decimal(0)]
    if low is not None:
        seeds += [Decimal(str(low))]
    if high is not None:
        seeds += [Decimal(str(high))]
    seen = set()
    for seed in seeds:
        for rounding in (ROUND_CEILING, ROUND_FLOOR):
            nearest = (seed / step).to_integral_value(rounding=rounding) * step
            for value in (nearest, nearest + step, nearest - step):
                if schema["type"] == "integer" and value != value.to_integral_value():
                    continue
                value = int(value) if value == value.to_integral_value() else float(value)
                if value not in seen:
                    seen.add(value)
                    yield value
