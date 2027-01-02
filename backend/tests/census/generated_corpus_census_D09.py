"""HTTP specifications from live fields; expected errors never come from HTTP."""
import json
from dataclasses import dataclass, field as option

from rest_framework import serializers as s

from tests.census.adapters.d09_depth import decoder_accepts
from tests.census.adapters.d09_fields import numeric_text_code
from tests.census.adapters.d09_text import text_contract
from tests.census.generated_reviews_census_D09 import root_decoder
from tests.census.corpus_census_D09 import (
    DEEP_ARRAY_JSON, DEEP_JSON, MALFORMED_JSON, NESTED, ROOT_CORPUS,
    TEXT_CORPUS, UNKNOWN, invalid_contract, opaque_json,
)


@dataclass(frozen=True)
class Probe:
    label: str
    change: dict = option(default_factory=dict)
    drop: tuple = ()
    errors: object = None
    wire_code: str = None
    raw: object = None
    refusal: object = None


def deep_object(prepared):
    return json.dumps(prepared.body).encode("utf-8")[:-1] + b"," + DEEP_JSON[1:]


def corpus(checked, *, transport, world=None):
    yield Probe("baseline")
    # Reviewed strict root decoder: keys that are not writable (unknown OR read-only) are refused, not discarded.
    strict = root_decoder(type(checked)) == "strict"
    for label, value in ROOT_CORPUS:
        yield Probe("root:" + label, raw=json.dumps(value, ensure_ascii=False).encode("utf-8"),
                    errors={"non_field_errors": ["null" if label == "null" else "invalid"]})
    for label, raw in MALFORMED_JSON:
        yield Probe("wire:" + label, raw=raw, wire_code="parse_error")
    for name, field in checked.fields.items():
        if field.read_only:
            # Selected tenant admission precedes serializer discarding, 481/494.
            refusal = (404, "not_found") if transport == "browser" else (403, "permission_denied")
            yield Probe("read-only:" + name, {name: {UNKNOWN: NESTED}},
                        errors={name: ["invalid"]} if strict and name != "makerspace" else None,
                        refusal=refusal if name == "makerspace" else None)
            continue
        invalid, code = invalid_contract(field)
        for index, value in enumerate(invalid):
            yield Probe(f"type:{name}:{index}", {name: value}, errors={name: [code]})
        yield Probe("null:" + name, {name: None}, errors=None if field.allow_null else {name: ["null"]})
        yield Probe("omitted:" + name, drop=(name,),
                    errors={name: ["required"]} if field.required and not checked.partial else None)
        for label, value in TEXT_CORPUS:
            if isinstance(field, s.ChoiceField):
                errors = [] if value in field.choices else ["invalid_choice"]
            elif isinstance(field, s.CharField):
                _value, errors = text_contract(field, label, value)
            elif opaque_json(field):
                errors = []
            else:
                errors = [numeric_text_code(field, value, code)]
            yield Probe(f"text:{name}:{label}", {name: value}, errors={name: list(errors)} if errors else None)
        if opaque_json(field):
            yield Probe("json-document:" + name, {name: {UNKNOWN: NESTED, "text": dict(TEXT_CORPUS)}})
        if type(field) in {s.ListField, s.DictField}:
            from tests.census.generated_collections_census_D09 import probes
            yield from probes(name, field, world)
    yield Probe("unknown", {UNKNOWN: {"document": NESTED, "text": dict(TEXT_CORPUS)}},
                errors={UNKNOWN: ["invalid"]} if strict else None)
    yield Probe("deep:array", raw=DEEP_ARRAY_JSON,
                errors={"non_field_errors": ["invalid"]} if decoder_accepts(DEEP_ARRAY_JSON) else None,
                wire_code=None if decoder_accepts(DEEP_ARRAY_JSON) else "parse_error")
    yield Probe("deep:object", raw=deep_object if decoder_accepts(DEEP_JSON) else DEEP_JSON,
                errors={"child": ["invalid"]} if strict and decoder_accepts(DEEP_JSON) else None,
                wire_code=None if decoder_accepts(DEEP_JSON) else "parse_error")
