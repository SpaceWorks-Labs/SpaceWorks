"""Construct JSON documents from the field's live OpenAPI grammar (D09 only).

Candidates are grammar witnesses, never object identities or signed proofs.
Both the declared grammar and the actual field/object validators must accept.
Only local references resolve; unbounded searches remain named gaps.
"""
from copy import deepcopy
from itertools import islice, product

from drf_spectacular.drainage import get_override
from jsonschema import Draft7Validator
from rest_framework import serializers as s

from tests.census.adapters.d07_regex import matching
from tests.census.adapters.d09_grammar import intersect, local_schema, numbers
from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter

LIMIT = 64


def declaration(field):
    return get_override(field, "field")


def grammar(field):
    declared = declaration(field)
    return declared if isinstance(declared, dict) else None


def checked_product(parts, path):
    # A witness needs one accepted combination, not the Cartesian universe.
    # Complete validators still run; exhaustion remains a construction gap.
    return islice(product(*parts), LIMIT)


def interleaved(streams):
    """Give every declared branch/optional property a turn before its peers."""
    pending = [iter(stream) for stream in streams]
    while pending:
        active = []
        for stream in pending:
            try:
                value = next(stream)
            except StopIteration:
                continue
            yield value
            active.append(stream)
        pending = active


def candidates(schema, path="$", depth=0):
    if depth > 16:
        raise UnsupportedAdapter(f"{path}: recursive/deep JSON grammar needs a domain constructor")
    schema = local_schema(schema, path=path)
    values = list(islice(_candidates(schema, path, depth), LIMIT))
    validator = Draft7Validator(schema, format_checker=Draft7Validator.FORMAT_CHECKER)
    accepted = [value for value in values if validator.is_valid(value)]
    if not accepted:
        raise UnsupportedAdapter(f"{path}: no constructed value satisfies the complete JSON grammar")
    return accepted


def _candidates(schema, path, depth):
    if not isinstance(schema, dict):
        raise UnsupportedAdapter(f"{path}: boolean/absent JSON grammar is not a concrete document")
    if "const" in schema:
        yield deepcopy(schema["const"])
        return
    if "enum" in schema:
        yield from deepcopy(schema["enum"])
        return
    for key in ("oneOf", "anyOf"):
        if key in schema:
            streams, gaps = [], []
            for index, branch in enumerate(schema[key]):
                try:
                    streams.append(candidates(branch, f"{path}.{key}[{index}]", depth + 1))
                except UnsupportedAdapter as error:
                    gaps.append(str(error))
            if not streams:
                raise UnsupportedAdapter(f"{path}: no constructible {key} branch: {gaps}")
            # This is one construction witness, not proof of every variant.
            # The full outer oneOf/anyOf still validates every returned value.
            yield from interleaved(streams)
            return
    if "allOf" in schema:
        yield from candidates(intersect(schema, path), path + ".allOf", depth + 1)
        return
    if "not" in schema or "if" in schema:
        raise UnsupportedAdapter(f"{path}: conditional grammar needs a domain constructor")
    kind = schema.get("type", "object" if "properties" in schema else None)
    if isinstance(kind, list):
        for option in kind:
            yield from candidates({**schema, "type": option}, path, depth + 1)
        return
    if kind == "object":
        properties = schema.get("properties", {})
        names = list(schema.get("required", ()))
        if any(name not in properties or properties[name].get("readOnly") for name in names):
            raise UnsupportedAdapter(f"{path}: required property lacks a writable declaration")
        minimum = schema.get("minProperties", 0)
        names += [name for name, child in properties.items() if name not in names
                  and not child.get("readOnly")][:max(0, minimum - len(names))]
        if len(names) < minimum:
            raise UnsupportedAdapter(f"{path}: additional property names need domain facts")
        parts = [candidates(properties[name], f"{path}.{name}", depth + 1) for name in names]
        streams = [(dict(zip(names, values)) for values in checked_product(parts, path))]
        # Optional keys can be required by an actual field's cross-field rule.
        # Offer declaration-derived peers; the complete grammar still validates.
        for name, child in properties.items():
            if name in names or child.get("readOnly"):
                continue
            try:
                peers = candidates(child, f"{path}.{name}", depth + 1)
            except UnsupportedAdapter:
                continue  # An optional undeclared protocol cannot erase required witnesses.
            base = next(checked_product(parts, path), None)
            if base is not None and len(names) < schema.get("maxProperties", LIMIT):
                streams.append([{**deepcopy(dict(zip(names, base))), name: value} for value in peers])
        yield from interleaved(streams)
    elif kind == "array":
        count = max(1, schema.get("minItems", 0))
        if schema.get("maxItems") == 0:
            yield []
            return
        if count > 16:
            raise UnsupportedAdapter(f"{path}: array minimum {count} needs a bounded domain fixture")
        if schema.get("minItems", 0) == 0:
            yield []
        if isinstance(schema.get("items"), list):
            items = schema["items"]
            if count > len(items):
                raise UnsupportedAdapter(f"{path}: tuple array needs additional item declarations")
            parts = [candidates(child, path + f"[{index}]", depth + 1)
                     for index, child in enumerate(items[:count])]
            yield from (list(values) for values in checked_product(parts, path))
            return
        items = candidates(schema.get("items", {}), path + "[]", depth + 1)
        if schema.get("uniqueItems"):
            distinct = []
            for item in items:
                if item not in distinct:
                    distinct.append(item)
            if len(distinct) < count:
                raise UnsupportedAdapter(f"{path}: not enough distinct declared item witnesses")
            yield distinct[:count]
        else:
            for item in items:
                yield [deepcopy(item) for _ in range(count)]
    elif kind == "string":
        if "pattern" in schema:
            field = s.RegexField(schema["pattern"], min_length=schema.get("minLength"),
                                 max_length=schema.get("maxLength"))
            yield matching(field, path)
        elif "format" in schema:
            formats = {"date": "2030-01-01", "date-time": "2030-01-01T12:00:00Z",
                       "email": "census@example.test", "uri": "https://example.com",
                       "uuid": "00000000-0000-0000-0000-000000000009", "byte": "eA=="}
            if schema["format"] not in formats:
                raise UnsupportedAdapter(f"{path}: format {schema['format']} needs domain facts")
            yield formats[schema["format"]]
        else:
            yield "x" * min(max(1, schema.get("minLength", 0)), schema.get("maxLength", LIMIT))
    elif kind in {"integer", "number"}:
        yield from numbers(schema)
    elif kind == "boolean":
        yield False
        yield True
    elif kind == "null":
        yield None
    else:
        raise UnsupportedAdapter(f"{path}: undeclared JSON type {kind!r}")
