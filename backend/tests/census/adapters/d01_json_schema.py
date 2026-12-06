"""D01 "documented JSON-schema body" contract (wave 696 round 2).

The signed Device Adapter API documents its request bodies as raw JSON-Schema dicts
(``extend_schema(request={"application/json": schema})``), not DRF serializers; the handlers validate them with
``apps.devices.adapters.schema.errors``. For such an operation the input contract is the documented schema itself:

* finite: every string has ``maxLength``, every number ``minimum`` and ``maximum``, every array ``maxItems`` and
  a finite ``items``, every object closed (``additionalProperties: false``) or fully described; enums are finite;
* boundary: for every keyword the value AT the limit is accepted and the value one past it refused, every enum
  member is accepted and an unknown one refused, a wrong JSON type is refused, a missing required key is refused
  and an unknown key refused on closed objects;
* omission: every optional property may be left out and, when present with a valid value, is accepted.

Samples are built from the schema's own keywords, never by calling the validator to choose them. The validator
is only the oracle under test; ``openapi()`` spellings (``nullable``) are translated back to type lists first.
"""
from copy import deepcopy
from functools import lru_cache

MAX_SAMPLE = 200_000
UUID_SAMPLE = "00000000-0000-4000-8000-000000000001"
WRONG = {"string": 1, "integer": "1", "number": "1", "boolean": "true", "array": "x", "object": []}


@lru_cache(maxsize=None)
def documented_body(operation):
    """The raw JSON-Schema dict documented as this operation's request body, or None."""
    from tests.census.adapters.d01_schema import schema_view
    if not hasattr(operation.callback, "cls"):
        return None
    try:
        _view, inspector = schema_view(operation)
        declared = inspector.get_request_serializer()
    except Exception:
        return None  # the ordinary mapping (d01_schema.request_schemas) reports its own failure
    if isinstance(declared, dict) and set(declared) == {"application/json"} and isinstance(declared["application/json"], dict):
        return declared["application/json"]
    return None


def untranslate(doc):
    """Undo ``openapi_adapter.openapi``: ``nullable`` becomes a ``null`` member of the type list."""
    out = {}
    for key, value in doc.items():
        if key == "nullable":
            continue
        if key == "properties":
            out[key] = {name: untranslate(item) for name, item in value.items()}
        elif key == "oneOf":
            # 1290 sweep: preserve each translated kind and its bounds; backend/apps/devices/openapi_adapter.py:52-58
            out[key] = [untranslate(branch) for branch in value]
        elif key in ("items", "additionalProperties") and isinstance(value, dict):
            out[key] = untranslate(value)
        else:
            out[key] = value
    if doc.get("nullable") and isinstance(out.get("type"), str):
        out["type"] = [out["type"], "null"]
    return out


def kinds(schema):
    found = schema.get("type")
    found = [found] if isinstance(found, str) else list(found or ())
    return [kind for kind in found if kind != "null"]


def finite_gaps(schema, path="$"):
    """Where the schema fails to recursively bound the input."""
    if "oneOf" in schema:
        # 1290 sweep: report the bounds of every alternative, including open object contents; backend/apps/devices/openapi_adapter.py:52-58
        if not schema["oneOf"]:
            return [f"{path}: empty oneOf"]
        return [gap for index, branch in enumerate(schema["oneOf"])
                for gap in finite_gaps(branch, f"{path}.oneOf[{index}]({branch.get('type', 'untyped')})")]
    if "enum" in schema:
        return []
    gaps, found = [], kinds(schema)
    if not found:
        return [f"{path}: untyped"]
    kind = found[0]
    if kind == "string" and "maxLength" not in schema:
        gaps.append(f"{path}: string without maxLength")
    if kind in ("integer", "number") and not {"minimum", "maximum"} <= set(schema):
        gaps.append(f"{path}: number without minimum and maximum")
    if kind == "array":
        if "maxItems" not in schema:
            gaps.append(f"{path}: array without maxItems")
        gaps += finite_gaps(schema["items"], path + "[]") if "items" in schema else [f"{path}: array without items"]
    if kind == "object":
        extra = schema.get("additionalProperties", True)
        if extra is not False:
            if "maxProperties" not in schema:
                gaps.append(f"{path}: open object without maxProperties")
            elif not isinstance(extra, dict):
                gaps.append(f"{path}: open object whose values are unbounded")
            else:
                gaps += finite_gaps(extra, path + "{}")
        for name, item in schema.get("properties", {}).items():
            gaps += finite_gaps(item, f"{path}.{name}")
    return gaps


def sized_string(schema, size):
    if schema.get("format") == "uuid" and size == 36:
        return UUID_SAMPLE
    return ("a" if schema.get("format") == "code" else "x") * size


def sample(schema):
    """A minimal valid document: required keys only, smallest in-range scalars."""
    if "enum" in schema:
        return schema["enum"][0]
    if "oneOf" in schema:
        # 1290 sweep: make containing objects' boundary witnesses use a typed event value; backend/apps/devices/openapi_adapter.py:52-58
        return sample(schema["oneOf"][0])
    kind = (kinds(schema) or ["null"])[0]
    if kind == "object":
        return {name: sample(schema["properties"][name]) for name in schema.get("required", ())}
    if kind == "array":
        return [sample(schema["items"]) for _ in range(schema.get("minItems", 0))]
    if kind == "string":
        return sized_string(schema, max(1, schema.get("minLength", 0)))
    if kind in ("integer", "number"):
        return schema.get("minimum", 0)
    return False if kind == "boolean" else None


def build(schema, path, value):
    """The sample with `value` placed at `path` (names and 0 for list items), every other part valid."""
    if not path:
        return value
    head, rest = path[0], path[1:]
    if head == 0:
        return [build(schema["items"], rest, value)]
    document = sample(schema)
    document[head] = build(schema["properties"][head], rest, value)
    return document


def node_cases(schema):
    """(value, accepted, label) for the node itself."""
    out, found = [], kinds(schema)
    if "null" in (schema.get("type") if isinstance(schema.get("type"), list) else []):
        out.append((None, True, "null"))
    if "enum" in schema:
        out += [(member, True, f"enum:{member!r}") for member in schema["enum"]]
        out.append(("__census_unknown_member__" if isinstance(schema["enum"][0], str) else -987654321, False, "enum:unknown"))
        return out
    kind = found[0]
    if kind in WRONG:
        out.append((deepcopy(WRONG[kind]), False, "wrong_type"))
    if kind == "string":
        for key, step in (("minLength", -1), ("maxLength", 1)):
            if key in schema and schema[key] + step <= MAX_SAMPLE:
                limit = schema[key]
                out.append((sized_string(schema, limit), True, key))
                if limit + step >= 0:
                    out.append((sized_string(schema, limit + step), False, key + ":outside"))
    elif kind in ("integer", "number"):
        for key, step in (("minimum", -1), ("maximum", 1)):
            if key in schema:
                out += [(schema[key], True, key), (schema[key] + step, False, key + ":outside")]
    elif kind == "object" and "maxProperties" in schema and isinstance(schema.get("additionalProperties"), dict):
        value = sample(schema["additionalProperties"])
        limit = schema["maxProperties"]
        out.append(({f"k{index}": deepcopy(value) for index in range(limit)}, True, "maxProperties"))
        out.append(({f"k{index}": deepcopy(value) for index in range(limit + 1)}, False, "maxProperties:outside"))
    elif kind == "array":
        for key, step in (("minItems", -1), ("maxItems", 1)):
            if key in schema and schema[key] + step >= 0 and schema[key] + step <= 1000 and "items" in schema:
                item = sample(schema["items"])
                out.append(([deepcopy(item) for _ in range(schema[key])], True, key))
                out.append(([deepcopy(item) for _ in range(schema[key] + step)], False, key + ":outside"))
    return out


def cases(schema, path=()):
    """Every (path, value, accepted, label) of the schema tree."""
    for value, accepted, label in node_cases(schema):
        yield path, value, accepted, label
    found = kinds(schema)
    if found[:1] == ["array"] and "items" in schema:
        yield from cases(schema["items"], (*path, 0))
    if found[:1] == ["object"]:
        for name, item in schema.get("properties", {}).items():
            yield from cases(item, (*path, name))


def object_cases(schema, path=()):
    """Required keys missing / unknown key on closed objects / optional keys present, per object node."""
    found = kinds(schema)
    if found[:1] == ["array"] and "items" in schema:
        yield from object_cases(schema["items"], (*path, 0))
    if found[:1] != ["object"]:
        return
    base = sample(schema)
    for name in schema.get("required", ()):
        yield (*path, "__missing__", name), {key: value for key, value in base.items() if key != name}, False, f"required:{name}"
    if schema.get("additionalProperties", True) is False:
        yield (*path, "__missing__", None), {**base, "__census_unknown_key__": 1}, False, "unknown_key"
    for name, item in schema.get("properties", {}).items():
        if name not in schema.get("required", ()):
            yield (*path, "__missing__", name), {**base, name: sample(item)}, True, f"optional:{name}"
        yield from object_cases(item, (*path, name))


def place(schema, path, value):
    """Like ``build`` but the object at ``path[:marker]`` is replaced whole (an ``object_cases`` entry)."""
    cut = path.index("__missing__") if "__missing__" in path else len(path)
    return build(schema, path[:cut], value)


def assert_finite(operation, doc):
    gaps = finite_gaps(untranslate(doc))
    assert gaps == [], {"operation": operation.key, "missing_finite_contracts": gaps}


def assert_boundaries(operation, doc, *, omission=False):
    """`omission` runs the optional-key cases (test 3); otherwise every other case (test 2)."""
    from apps.devices.adapters.schema import errors
    schema = untranslate(doc)
    assert errors(schema, sample(schema)) == [], (operation.key, "fixture gap: the derived minimal body is refused")
    objects = [case for case in object_cases(schema) if case[3].startswith("optional:") == omission]
    for path, value, accepted, label in (*(() if omission else cases(schema)), *objects):
        document = place(schema, path, value) if "__missing__" in path else build(schema, path, value)
        problems = errors(schema, document)
        assert (problems == []) == accepted, (operation.key, label, path, "accepted" if accepted else "refused", problems)
