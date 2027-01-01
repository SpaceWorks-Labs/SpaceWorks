"""D01 round 2: fixtures for function validators and for the generic JSON/Dict size bound.

A plain-function validator on a standard field (a CharField with ``validate_timezone``) is a semantic
rule the generic "x" * n samples cannot satisfy, so each function has ONE fixture here: a valid seed, a
valid value of an exact length (or SKIP when its grammar admits none), extra accept/refuse cases, and the
exact error codes when an over-length value also trips the function (DRF runs every validator and
collects all codes: kwarg ``validators`` first, then the field's own MaxLengthValidator).
Each function is pinned by source fingerprint, so editing it turns its fields red until re-reviewed.
"""
from dataclasses import dataclass

from tests.census.adapters.d01_domain_fields import SKIP, fingerprint


@dataclass(frozen=True)
class FunctionFixture:
    ref: str
    pin: str
    seed: object           # (field) -> valid value
    sized: object          # (field, size) -> valid value of that length, or SKIP
    cases: object          # (field) -> extra Boundary cases
    outside: object = None  # (field, name) -> error codes when an over-length value also fails the function
    entry_key: str = "entry"  # the key a DictField child boundary is probed under (a rule may allow only certain keys)
    inherent: bool = True   # False: the rule refuses the type's generic endpoint cases (date:max ...), so the fixture owns them
    owns: tuple = ()       # "choices"/"precision": the rule refuses some of that generic group, so ``cases`` covers all of it


def _boundary(*args, **kwargs):
    from tests.census.boundaries_census_D01 import Boundary
    return Boundary(*args, **kwargs)


def _map_sized(field, size):
    prefix = "https://a.co/"
    return prefix + "x" * (size - len(prefix)) if size >= len(prefix) else SKIP


def _map_cases(field):
    return (_boundary("map:query_fragment", "https://a.co/p?q=1#f"), _boundary("map:http", "http://a.co/", "invalid"),
            _boundary("map:ftp", "ftp://a.co/", "invalid"), _boundary("map:userinfo", "https://u:p@a.co/", "invalid"),
            _boundary("map:space", "https://a.co/a b", "invalid"))


def _tz_cases(field):
    # No IANA identifier is exactly max_length characters, so the length pair is expressed as one
    # over-length refusal: both the function and the column cap fail, in validator order.
    return (_boundary("tz:utc", "UTC"), _boundary("tz:named", "Asia/Kolkata"),
            _boundary("tz:unknown", "Not/AZone", "invalid_timezone"),
            _boundary("tz:over_length", "x" * (field.max_length + 1), ("invalid_timezone", "max_length")))


def _country_cases(field):
    return (_boundary("country:IN", "IN"), _boundary("country:unassigned", "QQ", "invalid_country"),
            _boundary("country:over_length", "INX", ("invalid_country", "max_length")))


def _hours_cases(field):
    return (_boundary("hours:empty", []), _boundary("hours:duplicate", [1, 1], "invalid"))


def _hours_outside(field, name):
    # validate_reminder_lead_hours also caps the list at 100, so one more item fails both validators.
    return ("invalid", "max_length") if name == "max_length" else None


def _opening_cases(field):
    return (_boundary("hours:always_open", {}), _boundary("hours:missing_exceptions", {"weekly": {}}, "invalid"))


def _opening_outside(field, name):
    # An over-size object also fails validate_opening_hours (its keys are no longer {weekly, exceptions}).
    return ("invalid", "max_length") if name == "max_length" else None


def _opening_sized(field, size):
    from tests.census.adapters.d01_round3_fields import opening_hours_sized
    return opening_hours_sized(field, size)


def _public_fields_sized(field, size):
    # Only "training" and "queue_eta" are valid, once each; a longer list is a deliberately invalid one.
    return ["training", "queue_eta", *(f"x{index}" for index in range(max(0, size - 2)))][:size]


def _public_fields_cases(field):
    return (_boundary("public_fields:empty", []), _boundary("public_fields:both", ["training", "queue_eta"]),
            _boundary("public_fields:duplicate", ["training", "training"], "invalid"),
            _boundary("public_fields:unknown", ["census"], "invalid"))


def _over_length_also_invalid(field, name):
    # The function also refuses the over-length list/colour set, so DRF reports both (MaxItems first).
    return ("max_length", "invalid") if name == "max_length" else None


def _colours_cases(field):
    return (_boundary("colours:two", ["Natural", "Black"]), _boundary("colours:empty", [], "invalid"),
            _boundary("colours:duplicate", ["Black", "black"], "invalid"),
            _boundary("colours:blank", [" "], "invalid"), _boundary("colours:not_a_list", "Black", "invalid"),
            _boundary("colours:long_name", ["x" * 101], "invalid"))


def _google_sized(field, size):
    prefix = "https://www.google.com/maps/"
    return prefix + "x" * (size - len(prefix)) if size >= len(prefix) else SKIP


def _google_cases(field):
    return (_boundary("gmaps:short_link", "https://goo.gl/maps/abc"),
            _boundary("gmaps:kgs", "https://g.co/kgs/abc"),
            _boundary("gmaps:http", "http://www.google.com/maps", "invalid"),
            _boundary("gmaps:other_host", "https://evil.example/maps", "invalid"),
            _boundary("gmaps:not_maps_path", "https://www.google.com/search", "invalid"),
            _boundary("gmaps:userinfo", "https://u:p@www.google.com/maps", "invalid"))


def _reserved_cases(field):
    from apps.encryption.crypto import ENVELOPE_PREFIX
    return (_boundary("name:plain", "Asha K"), _boundary("name:looks_encrypted", ENVELOPE_PREFIX + "x", "reserved_text"),
            _boundary("name:spaced", "  " + ENVELOPE_PREFIX + "x", "reserved_text"))


FIXTURES = {
    "refuse_reserved_text": FunctionFixture(
        "apps.accounts.account_names:refuse_reserved_text", "7eaf010a440d10df",
        seed=lambda field: "x", sized=lambda field, size: "x" * size, cases=_reserved_cases),
    "validate_public_fields": FunctionFixture(
        "apps.machines.public_detail_validation:validate_public_fields", "29ac335bb1fb436f",
        seed=lambda field: ["training"], sized=_public_fields_sized, cases=_public_fields_cases,
        outside=_over_length_also_invalid),
    "validate_colours": FunctionFixture(
        "apps.machines.models_materials:validate_colours", "cfc9921082808df7",
        seed=lambda field: ["Natural"], sized=lambda field, size: [f"c{index}" for index in range(size)],
        cases=_colours_cases, outside=_over_length_also_invalid),
    "validate_google_maps_url": FunctionFixture(
        "apps.makerspaces.validators:validate_google_maps_url", "36ae0fdce7a23266",
        seed=lambda field: "https://www.google.com/maps", sized=_google_sized, cases=_google_cases),
    "validate_opening_hours": FunctionFixture(
        "apps.makerspaces.profile_validation:validate_opening_hours", "dbf2e5915f920c07",
        seed=lambda field: {}, sized=_opening_sized, cases=_opening_cases, outside=_opening_outside),
    "validate_map_url": FunctionFixture(
        "apps.events.venue:validate_map_url", "98ae07a4fb3936a5",
        seed=lambda field: "https://a.co/x", sized=_map_sized, cases=_map_cases),
    "validate_timezone": FunctionFixture(
        "apps.makerspaces.profile_validation:validate_timezone", "bf2a89e26f122d87",
        seed=lambda field: "UTC", sized=lambda field, size: "UTC" if size == 3 else SKIP, cases=_tz_cases),
    "validate_country": FunctionFixture(
        "apps.makerspaces.profile_validation:validate_country", "12e185c0b2e824bf",
        seed=lambda field: "IN", sized=lambda field, size: "IN" if size == 2 else SKIP, cases=_country_cases),
    "validate_reminder_lead_hours": FunctionFixture(
        "apps.makerspaces.reminder_policy:validate_reminder_lead_hours", "a185333e835296c0",
        seed=lambda field: [1], sized=lambda field, size: list(range(1, size + 1)),
        cases=_hours_cases, outside=_hours_outside),
}


def function_fixture(field):
    """The fixture of the function validator on this field, or None; checks the audited pin."""
    for validator in field.validators:
        fixture = FIXTURES.get(getattr(validator, "__name__", None)) if type(validator).__name__ == "function" else None
        if fixture is not None and validator.__module__ == fixture.ref.partition(":")[0]:
            assert fingerprint(fixture.ref) == fixture.pin, (fixture.ref, "audited validator changed; re-review its D01 fixture")
            return fixture
    from tests.census.adapters.d01_method_fixtures import method_fixture
    return method_fixture(field)


def is_audited_function(validator):
    return type(validator).__name__ == "function" and validator.__name__ in FIXTURES \
        and validator.__module__ == FIXTURES[validator.__name__].ref.partition(":")[0]


def dict_sized(field, size, world, seed):
    """A JSON object of exactly `size` keys (DictField values come from its child's seed)."""
    from tests.census.boundaries_census_D01 import MAX_SAMPLE
    assert 0 <= size <= MAX_SAMPLE, "Large mapping requires an explicit bounded fixture"
    child = seed(field.child, world) if hasattr(field, "child") else 0
    assert size * (len(repr(child)) + 8) <= MAX_SAMPLE, "Large nested payload requires a bounded fixture"
    from copy import deepcopy
    return {f"k{index}": deepcopy(child) for index in range(size)}
