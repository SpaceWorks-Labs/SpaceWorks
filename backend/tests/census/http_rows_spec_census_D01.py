"""D01 rows: one hand-written HTTP input contract per write, proved in two halves.

1. Without a database the live serializer must be exactly the row (field set, required, null, blank, limits,
   choices), and every field must accept both of its borders and refuse the value next to them with DRF's code.
2. Over HTTP the row reuses a success test that already exists (`proof`). `http_proof_census_D01.prove` runs it up to its
   `hit`-th request to the route, the good one, and ends it there. Through the same client it first sends every refused body (missing,
   null, blank, too long, too small, wrong type, unknown key, not an object), each a 400 that names the field, with
   no row changed in any table. Then it sends the good body, at the accepted border where the row gives `accept`.

A row is written from the serializer and the view, never from an answer. If the reused test never reaches the
request, the proof fails: nothing is skipped.
"""
from dataclasses import dataclass, field as attribute, replace
from datetime import datetime
from uuid import uuid4

from rest_framework import serializers as s

from apps.core.input_bounds import MaxItemsValidator

BIG = 9223372036854775807


@dataclass(frozen=True)
class F:
    kind: str
    req: bool = False
    null: bool = False
    blank: bool = False
    lo: int | None = None
    hi: int | None = None
    of: object = None        # the child of a list, the fields of a nested object, the choices of a choice
    places: int | None = None
    sample: str = attribute(default="", compare=False)  # an accepted value where only a pattern says what is one


def text(hi=None, req=False, blank=False, null=False, kind="text", sample=""):
    return F(kind, req, null, blank, None, hi, sample=sample)


def whole(lo=None, hi=None, req=False, null=False):
    return F("whole", req, null, lo=lo, hi=hi)


def money(digits, places, lo=None, req=False):
    return F("money", req, lo=lo, hi=digits, places=places)


def many(of, lo=None, hi=None, req=False):
    return F("many", req, lo=lo, hi=hi, of=of)


def choice(*values, req=False, blank=False):
    return F("choice", req, blank=blank, of=tuple(values))


def nested(fields, req=False):
    return F("nested", req, of=tuple(sorted(fields.items())))


def bag(hi=None, req=False, null=False):
    return F("json", req, null, hi=hi)


def flag(req=False):
    return F("flag", req)


def uuid(req=False):
    return F("uuid", req)


def when(req=False):
    return F("when", req)


@dataclass(frozen=True)
class Use:
    """A fixture under the name the proving module imports it by (two borrowed files may both say `world`)."""
    fixture: str


@dataclass(frozen=True)
class Row:
    name: str
    method: str
    fields: dict
    proof: str                       # "tests/x.py::test_success"
    hit: int = 1                     # which request to the route in that test is the good one
    args: dict = attribute(default_factory=dict)      # its parametrized arguments; `Use` names a fixture of the caller
    ok: int = 200
    audit: str | None = None         # the action the good request records
    audits: int = 1                  # how many rows of it
    accept: dict = attribute(default_factory=dict)    # merged into the good body: the accepted border over HTTP
    unknown: bool = False            # the view refuses a key it does not know
    fields_key: str | None = None    # where the answer keeps the field errors, when not at the top
    query: dict | None = None        # the input is the query string; this is a well-formed one
    extra: object = None             # callable(send, body) for rules between fields or outside the body
    only_extra: bool = False         # the input is neither a JSON body nor a query of these fields


KINDS = ((s.BooleanField, "flag"), (s.UUIDField, "uuid"), (s.DecimalField, "money"), (s.IntegerField, "whole"),
         (s.ChoiceField, "choice"), (s.DateTimeField, "when"), (s.EmailField, "email"), (s.SlugField, "slug"),
         (s.RegexField, "regex"), (s.CharField, "text"), (s.JSONField, "json"), (s.ListField, "many"),
         (s.Serializer, "nested"))


def writable(root):
    return {name: field for name, field in root.fields.items() if not field.read_only}


def describe(field):
    """The live field in the row's own words."""
    kind = next(kind for cls, kind in KINDS if isinstance(field, cls))
    base = {"kind": kind, "req": field.required, "null": field.allow_null}
    if kind in {"text", "email", "slug", "regex"}:
        return F(**base, blank=field.allow_blank, lo=field.min_length, hi=field.max_length)
    if kind == "whole":
        return F(**base, lo=field.min_value, hi=field.max_value)
    if kind == "money":
        return F(**base, lo=None if field.min_value is None else int(field.min_value), hi=field.max_digits,
                 places=field.decimal_places)
    if kind == "choice":
        return F(**base, blank=field.allow_blank, of=tuple(field.choices))
    if kind == "json":
        limits = [check.limit_value for check in field.validators if isinstance(check, MaxItemsValidator)]
        return F(**base, hi=min(limits, default=None))
    if kind == "many":
        return F(**base, lo=field.min_length, hi=field.max_length, of=replace(describe(field.child), req=False))
    if kind == "nested":
        return F(**base, of=tuple(sorted((name, describe(child)) for name, child in writable(field).items())))
    return F(**base)


def email(size):
    """A valid address of exactly `size` characters (64 before the sign, labels of at most 63)."""
    rest = size - 64 - 1 - 64 - 64 - 3
    return f"{'a' * 64}@{'b' * 63}.{'c' * 63}.{'d' * rest}.ex"


def accepted(f):
    """Values on the accepted side of every border."""
    if f.sample:
        return [f.sample]
    if f.kind == "text":
        return ["x"] + (["x" * f.hi] if f.hi else []) + ([""] if f.blank else [])
    if f.kind == "slug":
        return ["x", "x" * f.hi]
    if f.kind == "email":
        return ["a@b.ex"] + ([email(f.hi)] if f.hi else [])
    if f.kind == "whole":
        return [1 if f.lo is None else f.lo] + ([f.hi] if f.hi else []) + ([None] if f.null else [])
    if f.kind == "money":
        top = "9" * (f.hi - f.places) + "." + "9" * f.places
        return ["0" if f.lo is None else str(f.lo), top]
    if f.kind == "many":
        one = accepted(f.of)[0]
        return [[one] * (f.lo or 0)] + ([[one] * f.hi] if f.hi else [])
    if f.kind == "json":
        return [{}] + ([{str(index): 1 for index in range(f.hi)}] if f.hi else []) + ([None] if f.null else [])
    if f.kind == "nested":
        return [{name: accepted(child)[0] for name, child in f.of}]
    return {"flag": [True, False], "uuid": [str(uuid4())], "choice": [*(f.of or ()), *([""] if f.blank else [])],
            "when": [datetime(2030, 1, 1).isoformat() + "Z"]}[f.kind]


def refused(f):
    """(value, code) pairs: the first value past every border, and the wrong types."""
    if not f.null:
        yield None, "null"
    if f.kind in {"text", "email", "slug", "regex"}:
        if not f.blank:
            yield "", "blank"
        yield {}, "invalid"
        if f.hi:
            yield (email(f.hi + 1) if f.kind == "email" else "x" * (f.hi + 1)), "max_length"
        if f.kind != "text":
            yield "not a value", "invalid"
    elif f.kind == "whole":
        if f.lo is not None:
            yield f.lo - 1, "min_value"
        if f.hi is not None:
            yield f.hi + 1, "max_value"
        yield "x", "invalid"
    elif f.kind == "money":
        if f.lo is not None:
            yield str(f.lo - 1), "min_value"
        yield "0." + "0" * f.places + "1", "max_decimal_places"
        yield "1" + "0" * (f.hi - f.places), "max_whole_digits"
        yield "x", "invalid"
    elif f.kind == "many":
        one = accepted(f.of)[0]
        yield "x", "not_a_list"
        if f.lo:
            yield [one] * (f.lo - 1), "min_length"
        if f.hi:
            yield [one] * (f.hi + 1), "max_length"
        for value, code in refused(f.of):
            yield [value], code
    elif f.kind == "json":
        if f.hi:
            yield {str(index): 1 for index in range(f.hi + 1)}, "max_length"
    elif f.kind == "nested":
        yield "x", "invalid"
        good = accepted(f)[0]
        for name, child in f.of:
            if child.req:
                yield {key: value for key, value in good.items() if key != name}, "required"
            for value, code in refused(child):
                yield {**good, name: value}, code
    else:
        yield "no such value", "invalid_choice" if f.kind == "choice" else "invalid"


def codes(value):
    if isinstance(value, dict):
        return [code for item in value.values() for code in codes(item)]
    if isinstance(value, (list, tuple)):
        return [code for item in value for code in codes(item)]
    return [getattr(value, "code", None)]
