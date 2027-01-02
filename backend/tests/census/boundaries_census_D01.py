"""Deterministic D01 boundary values; unsupported domains fail enrollment.

These are decoder oracles, not evidence of handler admission or persisted values.
Never call the validator under test to select a supposedly valid sample.
"""
from dataclasses import dataclass, replace
from copy import deepcopy
from datetime import UTC, date, datetime, time
from decimal import Decimal, localcontext
from math import nextafter, inf
from uuid import UUID

from django.contrib.auth.validators import UnicodeUsernameValidator
from django.core import validators as v
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework import serializers as s
from rest_framework.validators import UniqueValidator

from tests.census.adapters.d01_domain_fields import SKIP, check_pins, domain_for, regex_finite, unique_backed
from tests.census.adapters.d01_function_validators import (
    dict_sized, function_fixture, is_audited_function,
)

SAME = object()  # Boundary.expected default: the generic accepted_contract oracle decides.


@dataclass(frozen=True)
class Boundary:
    label: str
    value: object
    code: str | tuple[str, ...] | None = None
    # An accepted value whose decoded form differs from the input (a relation's row, a legacy token
    # mapped to its canonical value). A zero-argument callable is evaluated when the case runs.
    expected: object = SAME
    # Decoded by the field alone (``field.run_validation``), bypassing the parent serializer's
    # ``validate_<name>`` peer hooks: used for the generic JSON/Dict size bound, whose generic sample
    # is not a domain-valid document. The peer rules are the service-level suites' obligations.
    field_only: bool = False
    # A JSON/Dict case that is about the serializer's own ``validate_<name>`` rule keeps the whole decode.
    whole: bool = False


# Inherent finite domains, tested at both representation endpoints below.
# These are not exemptions for a route, custom subclass, or JSON payload.
INHERENT_DOMAINS = {
    s.BooleanField: "The complete finite domain is False and True; no numeric size applies.",
    s.UUIDField: "UUID has exactly 128 bits; probe 0, 2**128-1 and both out-of-range integer encodings.",
    s.DateField: "Date spans years 0001 through 9999; both adjacent year encodings must be invalid.",
    s.DateTimeField: "Datetime has a finite calendar representation; D04 additionally owns timezone semantics.",
    s.TimeField: "Time spans 00:00:00 through 23:59:59.999999; negative and 24-hour encodings are invalid.",
}

BOUND_TYPES = (v.MinLengthValidator, v.MaxLengthValidator, v.MinValueValidator, v.MaxValueValidator)
MAX_SAMPLE = 8 * 1_048_576  # 2 MiB import bodies (limit + 1) and 20 000-entry decision lists stay well under the memory cap
STANDARD_FIELDS = {
    s.CharField, s.SlugField, s.EmailField, s.URLField, s.IntegerField,
    s.FloatField, s.DecimalField, s.ChoiceField, s.MultipleChoiceField,
    s.BooleanField, s.ListField, s.ListSerializer, s.FileField, s.DictField, s.JSONField, *INHERENT_DOMAINS,
}


def is_url_text(field):
    """A URLField, or a CharField whose grammar is Django's URLValidator (model fields such as an OIDC issuer)."""
    return isinstance(field, s.URLField) or (
        type(field) is s.CharField and any(type(item) is v.URLValidator for item in field.validators))


def require_semantic_oracle(field):
    domain = domain_for(field)
    if domain is not None:
        check_pins(domain)  # The audited custom decoder is unchanged (wave 692 domain fixture).
        if domain.base is None:
            return  # Self-contained entry: its own cases own the semantics.
    kind = type(field) if domain is None else domain.base
    assert kind in STANDARD_FIELDS, (type(field), "custom/relational input needs a domain boundary fixture")
    for validator in field.validators:
        known = isinstance(validator, BOUND_TYPES)
        known |= type(validator).__name__ in {"ProhibitNullCharactersValidator", "ProhibitSurrogateCharactersValidator"}
        known |= isinstance(field, s.EmailField) and type(validator) is v.EmailValidator
        known |= is_audited_function(validator) and function_fixture(field) is not None
        known |= is_url_text(field) and type(validator) is v.URLValidator
        # A plain CharField whose one RegexValidator is its whole grammar is a RegexField in all but name.
        known |= domain is not None and domain.finite is regex_finite and type(validator) is v.RegexValidator
        known |= isinstance(field, s.SlugField) and type(validator) is v.RegexValidator
        known |= isinstance(field, s.RegexField) and type(validator) is v.RegexValidator
        # Uniqueness is a persistence check; it is only trusted when the model column really is unique.
        known |= isinstance(validator, UniqueValidator) and unique_backed(field, validator)
        # Django's standard username grammar admits our independent ASCII 'x'
        # samples. A custom regex/subclass still needs its own semantic fixture.
        known |= (type(validator) is UnicodeUsernameValidator
                  and validator.regex.pattern == r"^[\w.@+-]+\Z")
        assert known, (type(field), type(validator), "semantic validator needs an independent fixture")


def declared_limits(field):
    result = {}
    for name in ("min_length", "max_length", "min_value", "max_value", "max_digits", "decimal_places"):
        value = getattr(field, name, None)
        if value is not None:
            result[name] = value
    for validator in field.validators:
        if isinstance(validator, BOUND_TYPES):
            name = {v.MinLengthValidator: "min_length", v.MaxLengthValidator: "max_length",
                    v.MinValueValidator: "min_value", v.MaxValueValidator: "max_value"}
            kind = next(cls for cls in name if isinstance(validator, cls))
            value = validator.limit_value
            assert not callable(value), "Callable bounds need a fixture for their evaluation context"
            key = name[kind]
            if key in result:
                assert result[key] == value, (key, result[key], value, "conflicting declared/validator limits")
            result[key] = value
    return result


def text(field, size):
    assert 0 <= size <= MAX_SAMPLE, (size, "oversize fixture must be supplied without allocating unbounded RAM")
    if isinstance(field, s.EmailField):
        assert size >= 6, (size, "email length requires a semantic-domain fixture")
        return "x" * (size - 5) + "@a.co"
    if is_url_text(field):
        prefix = "https://a.co/"
        assert size >= len(prefix), (size, "URL length requires a semantic-domain fixture")
        return prefix + "x" * (size - len(prefix))
    assert not isinstance(field, s.RegexField), "RegexField requires a value matching its declared expression"
    return "x" * size


def seed(field, world=None):
    if isinstance(field, s.Serializer):
        from tests.census.adapters.d01_serializer_seeds import serializer_seed
        audited = serializer_seed(field)
        if audited is not None:
            return audited
        # A bounded list of serializers needs all required child fields. Use the
        # one shared sampler; it still refuses unseeded relations/domain facts.
        from tests.census.adapters.serializer_factory_D06 import World
        from tests.census.adapters.d07_inputs import payload
        return payload(field, world if world is not None else World())
    require_semantic_oracle(field)
    domain = domain_for(field)
    if domain is not None and domain.seed is not None:
        return domain.seed(field, world)
    fixture = function_fixture(field)
    if fixture is not None:
        return fixture.seed(field)
    limits = declared_limits(field)
    if isinstance(field, s.JSONField):
        return {"census": 1}
    if isinstance(field, s.DictField):
        return sized(field, 1, world=world)
    if isinstance(field, s.ChoiceField):
        assert field.choices, "An empty writable choice domain needs an explicit fixture"
        return next(iter(field.choices))
    if isinstance(field, s.BooleanField):
        return False
    if type(field) is s.FileField:
        return SimpleUploadedFile("census.txt", b"census", content_type="text/plain")
    if isinstance(field, s.CharField):
        minimum = 6 if isinstance(field, s.EmailField) else 13 if is_url_text(field) else 1
        return text(field, max(minimum, limits.get("min_length", 0)))
    if isinstance(field, (s.IntegerField, s.DecimalField, s.FloatField)):
        return limits.get("min_value", min(0, limits.get("max_value", 0)))
    if isinstance(field, (s.ListField, s.ListSerializer)):
        length = max(1, limits.get("min_length", 0))
        return sized(field, length, world=world)
    raise AssertionError(f"{type(field).__module__}.{type(field).__qualname__}: missing semantic seed")


def sized(field, size, *, world=None):
    domain = domain_for(field)
    if domain is not None and domain.sized is not None:
        return domain.sized(field, size, world)
    fixture = function_fixture(field)
    if fixture is not None:
        return fixture.sized(field, size)
    if isinstance(field, (s.JSONField, s.DictField)):
        return dict_sized(field, size, world, seed)
    if type(field) is s.FileField:
        # FileField.max_length limits the filename, not the uploaded byte count.
        assert 1 <= size <= MAX_SAMPLE, "File name needs a nonempty bounded fixture"
        upload = SimpleUploadedFile("x", b"census", content_type="text/plain")
        upload._name = "x" * size  # UploadedFile's name setter truncates to 255; the boundary needs the exact length.
        assert upload.name == "x" * size, "Upload constructor truncated the proposed filename boundary"
        return upload
    if isinstance(field, s.CharField):
        return text(field, size)
    if isinstance(field, (s.ListField, s.ListSerializer)):
        assert 0 <= size <= MAX_SAMPLE, "Large list requires an explicit bounded fixture"
        if size == 0:
            return []
        child = seed(field.child, world)
        assert size * len(repr(child)) <= MAX_SAMPLE, "Large nested payload requires a bounded fixture"
        from tests.census.adapters.d01_distinct import distinct_items
        return distinct_items(field.child, child, size) or [deepcopy(child) for _ in range(size)]
    raise AssertionError(f"{type(field)}: missing length-bound fixture")


def numeric_step(field, value, direction):
    if isinstance(field, s.DecimalField):
        places = field.decimal_places or 0
        return Decimal(str(value)) + direction * Decimal(1).scaleb(-places)
    if isinstance(field, s.FloatField):
        stepped = float(value) + direction
        return stepped if stepped != float(value) else nextafter(float(value), inf * direction)
    return value + direction


def boundaries(field, *, world=None):
    domain = domain_for(field)
    if domain is not None and domain.base is None:
        require_semantic_oracle(field)
        return tuple(domain.extra(field, world)) if domain.extra else ()
    extra = tuple(domain.extra(field, world)) if domain is not None and domain.extra else ()
    fixture = function_fixture(field)
    if fixture is not None:
        extra = (*extra, *fixture.cases(field))
    limits, cases = declared_limits(field), []
    if not limits and type(field) not in INHERENT_DOMAINS and not isinstance(field, s.ChoiceField) and not extra:
        return ()  # The companion enrollment assertion reports this missing contract.
    require_semantic_oracle(field)
    owned = fixture.owns if fixture is not None else ()
    if isinstance(field, s.ChoiceField) and "choices" not in owned:
        multiple = isinstance(field, s.MultipleChoiceField)
        cases += [Boundary(f"choice:{choice!r}", [choice] if multiple else choice)
                  for choice in field.choices]
        unknown = "__CENSUS_D01_UNKNOWN_CHOICE__"
        assert unknown not in field.choices
        cases.append(Boundary("unknown_choice", [unknown] if multiple else unknown, "invalid_choice"))
    for name in ("min_length", "max_length", "min_value", "max_value"):
        if name not in limits:
            continue
        value, length = limits[name], name.endswith("length")
        at_code = None
        if length and value == 0:
            if isinstance(field, s.CharField) and not field.allow_blank:
                at_code = "blank"
            if isinstance(field, (s.ListField, s.ListSerializer)) and not field.allow_empty:
                at_code = "empty"
        at_value = sized(field, value, world=world) if length else value
        if at_value is SKIP:
            continue  # The pattern admits no value of exactly this length (its own grammar is tighter).
        cases.append(Boundary(name, at_value, at_code))
        minimum = name.startswith("min")
        outside = value - 1 if minimum else value + 1
        if length:
            if outside < 0:  # There is no negative-length input to submit.
                continue
            code = "blank" if outside == 0 and isinstance(field, s.CharField) and not field.allow_blank else name
            if outside == 0 and isinstance(field, s.CharField) and field.allow_blank:
                code = None  # DRF deliberately permits an optional empty string.
            if outside == 0 and isinstance(field, (s.ListField, s.ListSerializer)) and not field.allow_empty:
                code = "empty"
            if is_url_text(field) and not minimum:
                # Django URLValidator independently caps the complete URL. DRF
                # accumulates its invalid code after MaxLengthValidator rather
                # than stopping at the first validator (r2: eight exact diffs).
                validators = [validator for validator in field.validators
                              if type(validator) is v.URLValidator]
                if any(outside > validator.max_length for validator in validators):
                    code = (name, "invalid")
            if not minimum and any(type(validator).__name__ == "MaxUtf8BytesValidator" for validator in field.validators):
                code = (name, name)  # the character cap and the byte cap (a Fernet column) both refuse, same code
            if fixture is not None and fixture.outside is not None:
                code = fixture.outside(field, name) or code
            outside_value = sized(field, outside, world=world)
            if outside_value is not SKIP:
                cases.append(Boundary(name + ":outside", outside_value, code))
        else:
            cases.append(Boundary(name + ":outside", numeric_step(field, value, -1 if minimum else 1), name))
    if isinstance(field, s.DecimalField) and field.max_digits is not None and "precision" not in owned:
        digits, places = field.max_digits, field.decimal_places or 0
        with localcontext() as context:
            context.prec = digits + places + 4
            quantum = Decimal(1).scaleb(-places)
            maximum = Decimal(10) ** (digits - places) - quantum
            # Explicit value limits may intentionally be tighter than representation.
            if limits.get("min_value", -maximum) <= maximum <= limits.get("max_value", maximum):
                cases.append(Boundary("precision:max", maximum))
            cases.append(Boundary("precision:max+1digit", maximum + quantum / 10, "max_digits"))
            if places < digits:
                cases.append(Boundary("scale:max+1place", quantum / 10, "max_decimal_places"))
    if type(field) is s.BooleanField and (fixture is None or fixture.inherent):
        cases.extend([Boundary("false", False), Boundary("true", True),
                      Boundary("bool:below", -1, "invalid"), Boundary("bool:above", 2, "invalid")])
    if type(field) is s.UUIDField and (fixture is None or fixture.inherent):
        cases.extend([Boundary("uuid:min", UUID(int=0)), Boundary("uuid:max", UUID(int=2**128 - 1)),
                      Boundary("uuid:below", -1, "invalid"), Boundary("uuid:above", 2**128, "invalid")])
    if type(field) is s.DateField and (fixture is None or fixture.inherent):
        cases.extend([Boundary("date:min", date.min), Boundary("date:max", date.max),
                      Boundary("date:below", "0000-12-31", "invalid"),
                      Boundary("date:above", "10000-01-01", "invalid")])
    if type(field) is s.DateTimeField and (fixture is None or fixture.inherent):
        cases.extend([Boundary("datetime:min", datetime.min.replace(tzinfo=UTC)),
                      Boundary("datetime:max", datetime.max.replace(tzinfo=UTC)),
                      Boundary("datetime:below", "0000-12-31T23:59:59Z", "invalid"),
                      Boundary("datetime:above", "10000-01-01T00:00:00Z", "invalid")])
    if type(field) is s.TimeField and (fixture is None or fixture.inherent):
        cases.extend([Boundary("time:min", time.min), Boundary("time:max", time.max),
                      Boundary("time:below", "-00:00:01", "invalid"),
                      Boundary("time:above", "24:00:00", "invalid")])
    result = (*cases, *extra)
    if isinstance(field, (s.JSONField, s.DictField)):
        result = tuple(replace(case, field_only=not case.whole) for case in result)
    return result


def finite_contract(field):
    """Absence of a domain fixture is a coverage gap, never a guessed exemption."""
    if type(field) in INHERENT_DOMAINS or isinstance(field, s.ChoiceField):
        return True
    domain = domain_for(field)
    if domain is not None and domain.finite is not None and domain.finite(field):
        return True
    return bool(declared_limits(field))
