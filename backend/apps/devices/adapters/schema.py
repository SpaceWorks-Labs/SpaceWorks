"""A tiny JSON Schema validator for the subset the adapter contract uses.

Supported keywords: type (object, array, string, integer, number, boolean, null or a list),
properties, required, additionalProperties (bool), items, prefixItems, enum, minimum, maximum, minLength,
maxLength, maxItems, minItems, maxProperties, format "uuid". The same dicts are exported as the published
``docs/device-adapters/schemas/*.json`` files, so the docs and the runtime cannot drift.
"""
import re
import uuid
from itertools import islice

from apps.devices.input_safety import JSON_TEXT_LIMIT, json_strings, storable_text

_TYPES = {
    "object": lambda v: isinstance(v, dict), "array": lambda v: isinstance(v, list),
    "string": lambda v: isinstance(v, str), "boolean": lambda v: isinstance(v, bool),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool), "null": lambda v: v is None,
}
_CODE = re.compile(r"^[a-z0-9][a-z0-9_.:-]{0,47}$")


def _item_schema(schema, index):
    prefix = schema.get("prefixItems", ())
    return prefix[index] if index < len(prefix) else schema.get("items", {})


def storage_errors(schema, value, path="$", *, limit=10, declared_lengths=True):
    """Check every string, including fields inside open JSON objects."""
    def problems():
        for parts, text in json_strings(value):
            contract = schema
            location = path
            for part in parts:
                if isinstance(part, int):
                    contract = _item_schema(contract, part)
                    location += f"[{part}]"
                else:
                    extra = contract.get("additionalProperties")
                    contract = contract.get("properties", {}).get(part, extra if isinstance(extra, dict) else {})
                    location += f".{part}" if part is not None else ".<field name>"
            bound = contract.get("maxLength", JSON_TEXT_LIMIT) if declared_lengths else JSON_TEXT_LIMIT
            code = storable_text(text, bound)
            if code is not None:
                yield f"{location}: {'wrong length' if code == 'max_length' else code}"

    return list(islice(problems(), limit))


def errors(schema, value, path="$", *, limit=None, storage=True):
    native = list(islice(_errors(schema, value, path), limit))
    if storage:
        reported = set(native)
        native.extend(problem for problem in storage_errors(schema, value, path, limit=limit, declared_lengths=False)
                      if problem not in reported)
    return native


def _errors(schema, value, path):
    """Yield contract diagnostics in the original order."""
    kinds = schema.get("type")
    if kinds is not None:
        kinds = [kinds] if isinstance(kinds, str) else kinds
        if not any(_TYPES[kind](value) for kind in kinds):
            yield f"{path}: expected {'/'.join(kinds)}"
            return
    if "enum" in schema and value not in schema["enum"]:
        yield f"{path}: not an allowed value"
    if isinstance(value, bool):
        return
    if isinstance(value, (int, float)):
        if "minimum" in schema and value < schema["minimum"]:
            yield f"{path}: below minimum"
        if "maximum" in schema and value > schema["maximum"]:
            yield f"{path}: above maximum"
    elif isinstance(value, str):
        if not schema.get("minLength", 0) <= len(value) <= schema.get("maxLength", JSON_TEXT_LIMIT):
            yield f"{path}: wrong length"
        if schema.get("format") == "uuid":
            try:
                uuid.UUID(value)
            except ValueError:
                yield f"{path}: not a uuid"
        if schema.get("format") == "code" and not _CODE.fullmatch(value):
            yield f"{path}: not a code"
    elif isinstance(value, list):
        if not schema.get("minItems", 0) <= len(value) <= schema.get("maxItems", 10 ** 6):
            yield f"{path}: wrong item count"
        if "items" in schema or "prefixItems" in schema:
            for index, item in enumerate(value):
                yield from _errors(_item_schema(schema, index), item, f"{path}[{index}]")
    elif isinstance(value, dict):
        props = schema.get("properties", {})
        extra = schema.get("additionalProperties", True)
        if len(value) > schema.get("maxProperties", 10 ** 6):
            yield f"{path}: too many fields"
        for key in schema.get("required", ()):
            if key not in value:
                yield f"{path}.{key}: required"
        for key, item in value.items():
            name = "<field name>" if isinstance(key, str) and storable_text(key) else key
            location = f"{path}.{name}"
            if key in props:
                yield from _errors(props[key], item, location)
            elif isinstance(extra, dict):
                yield from _errors(extra, item, location)
            elif extra is False:
                yield f"{location}: unknown field"


def obj(props, required=(), *, extra=False):
    return {"type": "object", "properties": props, "required": list(required), "additionalProperties": extra}


def text(limit=120, **extra):
    return {"type": "string", "maxLength": limit, **extra}


def num(minimum=None, maximum=None, kind="number"):
    out = {"type": kind}
    if minimum is not None:
        out["minimum"] = minimum
    if maximum is not None:
        out["maximum"] = maximum
    return out


UUID = {"type": "string", "format": "uuid", "maxLength": 36, "minLength": 36}
EPOCH = num(0, 4102444800, "integer")
PERCENT = num(0, 100, "integer")
CODE = {"type": "string", "format": "code", "maxLength": 48}
