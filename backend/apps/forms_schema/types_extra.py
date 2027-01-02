"""Google-Forms-class question types layered on the closed v2 schema (JOIN-B, decision 975/8).

Each type carries its configuration under one key (`scale`, `grid`, `consent`) so that the v2 key set stays
closed and `schema_version` stays 2. Old schemas contain none of these keys and validate exactly as before.

    linear_scale  {"scale": {"min": 0|1, "max": 2..10, "min_label": "...", "max_label": "..."}}   answer: int
    rating        {"scale": {"max": 3..10}}                                                       answer: int 1..max
    grid_single   {"grid": {"rows": [{id,label}], "columns": [{id,label}], "require_each_row": bool}}
                  answer: {row_id: column_id}
    grid_multi    same config; answer: {row_id: [column_id, ...]}
    dropdown      like single_choice (options + {"option_id": ...} answer)
    time          answer: "HH:MM" (24h)
    signature     {"consent": {"statement": "..."}}  answer: {"typed_name": str, "agreed": true}
"""
import re
from django.utils.translation import gettext
from .pattern_safety import safe_fullmatch
from .profile_fields import ProfileValueError, text

EXTRA_TYPES = ("linear_scale", "rating", "grid_single", "grid_multi", "dropdown", "time", "signature")
GRID_TYPES = {"grid_single", "grid_multi"}
SCALE_TYPES = {"linear_scale", "rating"}
EXTRA_KEYS = {"scale", "grid", "consent", "pattern", "pattern_message"}
PATTERN_TYPES = {"short_text", "long_text", "email", "phone", "url"}
_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_TIME = re.compile(r"^([01][0-9]|2[0-3]):[0-5][0-9]$")
# ReDoS guard: see pattern_safety.py (parsed-pattern allow-list, input cap, match timeout).


def _fail(message):
    from .schema_v2 import fail
    fail(message)


def _label(value, maximum=200, *, blank=False):
    from .schema_v2 import label
    return label(value, maximum, blank=blank)


def _scale(raw, kind):
    allowed = {"max"} if kind == "rating" else {"min", "max", "min_label", "max_label"}
    if not isinstance(raw, dict) or set(raw) - allowed or "max" not in raw:
        _fail("Configure the scale with its limits.")
    low = raw.get("min", 1)
    high = raw["max"]
    if type(low) is not int or low not in (0, 1) or type(high) is not int:
        _fail("A scale starts at 0 or 1.")
    if kind == "rating" and not 3 <= high <= 10:
        _fail("A rating has 3 to 10 steps.")
    if kind == "linear_scale" and not 2 <= high <= 10:
        _fail("A scale ends between 2 and 10.")
    result = {"max": high} if kind == "rating" else {"min": low, "max": high}
    for key in ("min_label", "max_label"):
        if key in raw:
            result[key] = _label(raw[key], 60, blank=True)
    return result


def _axis(raw, name):
    if not isinstance(raw, list) or not 1 <= len(raw) <= 20:
        _fail(f"Use 1-20 grid {name}.")
    seen, result = set(), []
    for item in raw:
        if not isinstance(item, dict) or set(item) != {"id", "label"}:
            _fail("A grid row or column needs an ID and label.")
        iid = item["id"]
        if not isinstance(iid, str) or not _ID.fullmatch(iid) or iid in seen:
            _fail("Use unique stable grid IDs.")
        seen.add(iid)
        result.append({"id": iid, "label": _label(item["label"])})
    return result


def _grid(raw):
    if not isinstance(raw, dict) or set(raw) - {"rows", "columns", "require_each_row"} or not {"rows", "columns"} <= set(raw):
        _fail("Configure the grid with rows and columns.")
    if type(raw.get("require_each_row", False)) is not bool:
        _fail("require_each_row must be boolean.")
    return {"rows": _axis(raw["rows"], "rows"), "columns": _axis(raw["columns"], "columns"),
            "require_each_row": raw.get("require_each_row", False)}


def validate_pattern(pattern):
    if not isinstance(pattern, str) or not 1 <= len(pattern) <= 200:
        _fail("Use a pattern of 1-200 characters.")
    try:
        re.compile(pattern)
    except (re.error, OverflowError, RecursionError):
        _fail("This pattern is not a valid regular expression.")
    from .pattern_safety import is_safe_pattern
    if not is_safe_pattern(pattern):
        _fail("This pattern is too complex; simplify it.")
    return pattern


def normalize_extras(raw, kind):
    """Extra, type-specific configuration for one question; refuses config that does not match its type."""
    result = {}
    for key, kinds, normalizer in (("scale", SCALE_TYPES, lambda r: _scale(r, kind)), ("grid", GRID_TYPES, _grid),
                                   ("consent", {"signature"}, None)):
        if kind in kinds:
            if key == "consent":
                cfg = raw.get("consent")
                if not isinstance(cfg, dict) or set(cfg) != {"statement"}:
                    _fail("Write the statement the member agrees to.")
                result["consent"] = {"statement": _label(cfg["statement"], 2000)}
            else:
                result[key] = normalizer(raw.get(key))
        elif key in raw:
            _fail("Configuration must match the question type.")
    if "pattern" in raw or "pattern_message" in raw:
        if kind not in PATTERN_TYPES or "pattern" not in raw:
            _fail("A pattern applies to text, email, phone and link questions.")
        result["pattern"] = validate_pattern(raw["pattern"])
        if "pattern_message" in raw:
            result["pattern_message"] = _label(raw["pattern_message"], 200, blank=True)
    return result


def normalize_extra_answer(question, value):
    kind = question["type"]
    if kind in SCALE_TYPES:
        cfg = question["scale"]
        low = 1 if kind == "rating" else cfg["min"]
        if type(value) is not int or not low <= value <= cfg["max"]:
            raise ProfileValueError(gettext("Choose a value on the scale."))
        return value
    if kind in GRID_TYPES:
        return _grid_answer(question, value)
    if kind == "time":
        if not isinstance(value, str) or not _TIME.fullmatch(value):
            raise ProfileValueError(gettext("Use a time like 14:30."))
        return value
    if kind == "signature":
        if (not isinstance(value, dict) or set(value) != {"typed_name", "agreed"} or value["agreed"] is not True):
            raise ProfileValueError(gettext("Agree and type your full name to sign."))
        return {"typed_name": text(value["typed_name"], 200), "agreed": True}
    raise ProfileValueError("Unsupported question type.")


def _grid_answer(question, value):
    multi = question["type"] == "grid_multi"
    rows = {row["id"] for row in question["grid"]["rows"]}
    columns = [column["id"] for column in question["grid"]["columns"]]
    if not isinstance(value, dict) or not value or set(value) - rows:
        raise ProfileValueError(gettext("Answer the rows of the grid."))
    if question["grid"]["require_each_row"] and set(value) != rows:
        raise ProfileValueError(gettext("Answer every row."))
    result = {}
    for row in question["grid"]["rows"]:
        if row["id"] not in value:
            continue
        picked = value[row["id"]]
        picked = picked if multi else [picked]
        if (not isinstance(picked, list) or not picked or any(not isinstance(p, str) or p not in columns for p in picked)
                or len(set(picked)) != len(picked)):
            raise ProfileValueError(gettext("Choose from the listed answers, each one only once."))
        result[row["id"]] = [c for c in columns if c in picked] if multi else picked[0]
    return result


def check_pattern(question, value):
    """Server-side regex validator for text-like answers; whole-value match on already length-capped input."""
    pattern = question.get("pattern")
    if pattern and not safe_fullmatch(pattern, value):
        raise ProfileValueError(question.get("pattern_message") or gettext("This answer does not match the required format."))
    return value
