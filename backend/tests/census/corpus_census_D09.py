"""Deterministic D09 corpus. Callers must not mutate its shared JSON values."""
from rest_framework import serializers as s

MARKUP = '<script>alert("D09")</script><img src=x onerror=alert("D09")>'
UNICODE = "\u202e\u2066\u200b\u200d\u0645\u0631\u062d\u0628\u0627\U0001f527"
# Just under the 1 MiB request cap (decision 2402), so the field rules still answer; the cap has its own tests.
MEGABYTE = "X" * 1_000_000
TRAVERSAL = "../../../../etc/passwd"
UNKNOWN = "__CENSUS_D09_UNKNOWN__"
NESTED = UNKNOWN
for _depth in range(128):
    NESTED = {"child": NESTED}
# Construct bytes directly: json.dumps on a Python object this deep could fail in
# the test harness before the production parser sees the hostile request.
DEEP_JSON = b'{"child":' * 2048 + b'0' + b'}' * 2048
DEEP_ARRAY_JSON = b'[' * 2048 + b'0' + b']' * 2048
MALFORMED_JSON = (
    ("truncated", b'{"field":'), ("trailing", b'{}{}'),
    ("raw-nul", b'{"field":"a\x00b"}'), ("invalid-utf8", b'{"field":"\xff"}'),
    ("nan", b'{"field":NaN}'), ("infinity", b'{"field":Infinity}'),
)

ROOT_CORPUS = (
    ("array", []), ("array-of-objects", [{}]), ("string", "text"),
    ("integer", 7), ("float", 1.25), ("boolean", True), ("null", None),
    ("megabyte", MEGABYTE), ("markup", MARKUP), ("nul", "before\x00after"),
    ("unicode", UNICODE), ("traversal", TRAVERSAL),
    ("windows-traversal", "..\\..\\Windows\\system.ini"),
)
TEXT_CORPUS = (
    ("megabyte", MEGABYTE), ("markup", MARKUP), ("nul", "before\x00after"),
    ("unicode", UNICODE), ("posix-traversal", TRAVERSAL),
    ("windows-traversal", "..\\..\\Windows\\system.ini"),
)

# Exact wire-type contracts; subclasses with additional semantics remain visible
# through run_validation below. A new field family requires an explicit adapter.
INVALID_TYPES = (
    (s.ChoiceField, ({"bad": True}, [UNKNOWN], UNKNOWN), "invalid_choice"),
    (s.BooleanField, ({"bad": True}, [], UNKNOWN, 7, 1.25), "invalid"),
    (s.CharField, ({"bad": True}, [], True, NESTED), "invalid"),
    (s.IntegerField, ({"bad": True}, [], UNKNOWN, True, 1.25, NESTED), "invalid"),
    (s.FloatField, ({"bad": True}, [], UNKNOWN, NESTED), "invalid"),
    (s.DecimalField, ({"bad": True}, [], UNKNOWN, True), "invalid"),
    (s.DateTimeField, ({"bad": True}, [], UNKNOWN, 7, 1.25, True), "invalid"),
    (s.DateField, ({"bad": True}, [], UNKNOWN, 7, 1.25, True), "invalid"),
    (s.TimeField, ({"bad": True}, [], UNKNOWN, 7, 1.25, True), "invalid"),
    (s.DurationField, ({"bad": True}, [], UNKNOWN, True), "invalid"),
    (s.UUIDField, ({"bad": True}, [], UNKNOWN, 1.25), "invalid"),
    (s.FileField, ({"bad": True}, [], UNKNOWN, 7, 1.25, True), "invalid"),
    (s.ListSerializer, ({"bad": True}, "text", 7, 1.25, True), "not_a_list"),
    (s.ListField, ({"bad": True}, "text", 7, 1.25, True), "not_a_list"),
    (s.DictField, ([], "text", 7, 1.25, True), "not_a_dict"),
    (s.PrimaryKeyRelatedField, ({"bad": True}, []), "incorrect_type"),
    (s.ManyRelatedField, ("text", 7, 1.25, True), "not_a_list"),
    (s.Serializer, (7, "text"), "invalid"),
)


def invalid_contract(field):
    from tests.census.adapters.d09_fields import custom_invalid
    custom = custom_invalid(field)
    if custom is not None:
        return custom
    # MultipleChoiceField has a list contract, unlike ChoiceField.
    if isinstance(field, s.MultipleChoiceField):
        return ("text", 7, 1.25, True), "not_a_list"
    for family, payloads, code in INVALID_TYPES:
        if isinstance(field, family):
            return payloads, code
    if opaque_json(field):
        return (), None  # Opaque JSON has no incorrect JSON wire type.
    # Custom standalone fields normally raise DRF's explicit default invalid code.
    # Their precise type policy needs an adapter; fail rather than silently omit it.
    raise AssertionError(f"Unreviewed input field family: {type(field)}")


def opaque_json(field):
    from tests.census.adapters.d09_fields import plain_json
    return plain_json(field)
