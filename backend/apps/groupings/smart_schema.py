"""Decision 960 (item 4): the smart-group condition language and its validator.

A condition is a tree:

    {"all": [node, ...]}      every node matches            (AND, may be empty = every member)
    {"any": [node, ...]}      at least one matches          (OR, needs one or more)
    {"not": node}             the node does not match       (NOT)
    leaf                      {"field": ..., "op": ..., "value": ..., ["key"|"dimension": ...]}

Leaf fields (the only ones; anything else is a 400 `smart_group_invalid`):

    status      in     value: ["active", "revoked"]
    plan        in     value: [plan ids]           the plan of the member's latest non-cancelled term
    unit        in     value: [unit ids]           the unit or anything beneath it
    grouping    in|empty   dimension: id, value: [value ids]   the value or anything beneath it; `empty` = none held
    joined      before|after (ISO date) | within_last_days (int)          membership created date
    expires     before|after (ISO date) | within_next_days | within_last_days   end of the latest term
    answer      eq|in|contains|not_empty   key: the question id on the join form (sensitive answers never match)
    age         eq|gt|gte|lt|lte  value: whole years (birth date of a join answer or a minor profile)

`validate(definition, space)` returns the normalised tree or raises `SmartGroupError` (HTTP 400). Everything a leaf
names (plan, unit, dimension, values) must belong to the space: a cross-tenant id is refused, never matched.
"""
from datetime import date

from django.utils.translation import gettext
from rest_framework.exceptions import APIException

MAX_DEPTH = 5
MAX_NODES = 40
MAX_PYTHON_LEAVES = 3  # answer / age leaves decrypt join answers; bounded per group
DATE_OPS = {"joined": ("before", "after", "within_last_days"),
            "expires": ("before", "after", "within_next_days", "within_last_days")}
FIELD_OPS = {"status": ("in",), "plan": ("in",), "unit": ("in",), "grouping": ("in", "empty"),
             "answer": ("eq", "in", "contains", "not_empty"), "age": ("eq", "gt", "gte", "lt", "lte"), **DATE_OPS}


class SmartGroupError(APIException):
    status_code = 400

    def __init__(self, detail):
        super().__init__({"code": "smart_group_invalid", "detail": detail}, code="smart_group_invalid")


def _fail(message):
    raise SmartGroupError(message)


def _ids(value, what):
    if not isinstance(value, list) or not value or len(value) > 200 or not all(
            isinstance(item, int) and not isinstance(item, bool) and item > 0 for item in value):
        _fail(gettext("%(what)s needs a list of ids.") % {"what": what})
    return sorted(set(value))


def _owned(model, space, ids, what):
    if model.objects.filter(makerspace=space, pk__in=ids).count() != len(ids):
        _fail(gettext("Unknown %(what)s for this makerspace.") % {"what": what})


def _leaf(node, space):
    from apps.groupings.models import GroupingDimension, GroupingValue
    from apps.makerspaces.models import MakerspaceMembership, MembershipPlan
    from apps.makerspaces.models_member_units import MemberUnit
    field, op = node.get("field"), node.get("op")
    from apps.groupings.smart_extra import PREDICATES
    if field in PREDICATES and op in PREDICATES[field].ops:  # a leaf another core app registered (join package)
        return {"field": field, "op": op, **PREDICATES[field].validate(node, space)}
    if field not in FIELD_OPS or op not in FIELD_OPS[field]:
        _fail(gettext("Unknown condition."))
    out = {"field": field, "op": op}
    value = node.get("value")
    if field == "status":
        allowed = {choice for choice, _ in MakerspaceMembership._meta.get_field("status").choices}
        if not isinstance(value, list) or not value or not set(value) <= allowed:
            _fail(gettext("Choose membership statuses."))
        out["value"] = sorted(set(value))
    elif field == "plan":
        out["value"] = _ids(value, gettext("A plan condition"))
        _owned(MembershipPlan, space, out["value"], gettext("plan"))
    elif field == "unit":
        out["value"] = _ids(value, gettext("A unit condition"))
        _owned(MemberUnit, space, out["value"], gettext("unit"))
    elif field == "grouping":
        dimension = node.get("dimension")
        if not isinstance(dimension, int) or not GroupingDimension.objects.filter(makerspace=space, pk=dimension).exists():
            _fail(gettext("Unknown dimension for this makerspace."))
        out["dimension"] = dimension
        if op == "in":
            out["value"] = _ids(value, gettext("A grouping condition"))
            if GroupingValue.objects.filter(makerspace=space, dimension_id=dimension, pk__in=out["value"]).count() != len(out["value"]):
                _fail(gettext("Unknown value for this dimension."))
    elif field in DATE_OPS:
        if op in ("before", "after"):
            try:
                out["value"] = date.fromisoformat(str(value)).isoformat()
            except ValueError:
                _fail(gettext("Use a date as YYYY-MM-DD."))
        else:
            if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= 3650:
                _fail(gettext("Use a number of days between 0 and 3650."))
            out["value"] = value
    elif field == "answer":
        key = node.get("key")
        if not isinstance(key, str) or not key or len(key) > 64:
            _fail(gettext("Name the question."))
        out["key"] = key
        if op == "in":
            if not isinstance(value, list) or not value or len(value) > 50 or not all(
                    isinstance(item, str) and 0 < len(item) <= 200 for item in value):
                _fail(gettext("Give a short list of answers."))
            out["value"] = value
        elif op != "not_empty":
            if not isinstance(value, str) or not value or len(value) > 200:
                _fail(gettext("Give the answer to compare with."))
            out["value"] = value
    else:  # age
        if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= 150:
            _fail(gettext("Use an age in whole years."))
        out["value"] = value
    return out


def validate(definition, space):
    """The normalised tree. `{}` / None is `{"all": []}` (every member)."""
    counter = [0]
    heavy = [0]

    def walk(node, depth):
        counter[0] += 1
        if depth > MAX_DEPTH or counter[0] > MAX_NODES or not isinstance(node, dict):
            _fail(gettext("This condition is too large or malformed."))
        keys = [key for key in ("all", "any", "not") if key in node]
        if keys:
            if len(keys) != 1 or len(node) != 1:
                _fail(gettext("Use one of all, any or not in each group."))
            if keys[0] == "not":
                return {"not": walk(node["not"], depth + 1)}
            items = node[keys[0]]
            if not isinstance(items, list) or (keys[0] == "any" and not items):
                _fail(gettext("A group needs a list of conditions."))
            return {keys[0]: [walk(item, depth + 1) for item in items]}
        leaf = _leaf(node, space)
        from apps.groupings.smart_extra import PREDICATES
        if leaf["field"] in ("answer", "age") or leaf["field"] in PREDICATES:
            heavy[0] += 1
            if heavy[0] > MAX_PYTHON_LEAVES:
                _fail(gettext("Use at most %(n)d answer or age conditions in one group.") % {"n": MAX_PYTHON_LEAVES})
        return leaf

    return walk(definition or {"all": []}, 1)
