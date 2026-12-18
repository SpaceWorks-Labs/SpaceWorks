"""Generate the shortest plain string a declared RegexField pattern accepts.

Walks the compiled pattern's parse tree (literals, classes, categories, repeats,
groups, first alternative). Anything else (lookarounds, backreferences) is an
explicit adapter gap. The result is re-checked by every field validator.
"""
import re
from re import _constants as c
from re import _parser as parser

from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter

CATEGORY = {c.CATEGORY_DIGIT: "0", c.CATEGORY_WORD: "a", c.CATEGORY_SPACE: " ",
            c.CATEGORY_NOT_DIGIT: "a", c.CATEGORY_NOT_WORD: "-", c.CATEGORY_NOT_SPACE: "a"}


# Review R1 finding 7: each category's class escape, including the NOT ones;
# an unmapped category is a named adapter gap, never an re.error.
CLASS_ESCAPE = {c.CATEGORY_DIGIT: r"\d", c.CATEGORY_WORD: r"\w", c.CATEGORY_SPACE: r"\s",
                c.CATEGORY_NOT_DIGIT: r"\D", c.CATEGORY_NOT_WORD: r"\W", c.CATEGORY_NOT_SPACE: r"\S"}


def category(value):
    if value not in CATEGORY or value not in CLASS_ESCAPE:
        raise UnsupportedAdapter(f"regex category {value} needs a semantic sample")
    return CATEGORY[value]


def one(items):
    """One character of a character class: the first positive member."""
    if items and items[0][0] is c.NEGATE:
        for candidate in "a0-_A":
            if not any(_contains(items[1:], candidate)):
                return candidate
        raise UnsupportedAdapter("negated character class")
    for op, value in items:
        if op is c.LITERAL:
            return chr(value)
        if op is c.RANGE:
            return chr(value[0])
        if op is c.CATEGORY:
            return category(value)
    raise UnsupportedAdapter("empty character class")


def _contains(items, char):
    for op, value in items:
        if op is c.CATEGORY:
            category(value)
            yield re.fullmatch("[" + CLASS_ESCAPE[value] + "]", char) is not None
        elif op in (c.LITERAL, c.RANGE):
            yield (op is c.LITERAL and chr(value) == char) or (
                op is c.RANGE and value[0] <= ord(char) <= value[1])
        else:
            raise UnsupportedAdapter(f"regex class member {op} needs a semantic sample")


def build(pattern):
    out = []
    for op, value in pattern:
        if op is c.LITERAL:
            out.append(chr(value))
        elif op is c.ANY:
            out.append("a")
        elif op is c.NOT_LITERAL:
            out.append("b" if value == ord("a") else "a")
        elif op is c.IN:
            out.append(one(value))
        elif op is c.CATEGORY:
            out.append(category(value))
        elif op in (c.MAX_REPEAT, c.MIN_REPEAT, getattr(c, "POSSESSIVE_REPEAT", None)):
            low, _high, item = value
            out.append(build(item) * low)
        elif op is c.SUBPATTERN:
            out.append(build(value[-1]))
        elif op is c.ATOMIC_GROUP:
            out.append(build(value))
        elif op is c.BRANCH:
            out.append(build(value[1][0]))
        elif op is c.AT:
            continue
        else:
            raise UnsupportedAdapter(f"regex construct {op} needs a semantic sample")
    return "".join(out)


def matching(field, name):
    validators = [item for item in field.validators if hasattr(item, "regex")]
    if len(validators) != 1:
        raise UnsupportedAdapter(f"{name}: expected one regex validator, found {len(validators)}")
    regex = validators[0].regex
    from tests.census.adapters.serializer_factory_D06 import _value
    try:
        ordinary = _value(field, None, name)  # Keep the shared sample when it already matches.
    except UnsupportedAdapter:
        ordinary = None
    value = ordinary if isinstance(ordinary, str) and regex.search(ordinary) else build(
        parser.parse(regex.pattern, regex.flags))
    if field.min_length and len(value) < field.min_length:
        raise UnsupportedAdapter(f"{name}: shortest regex match is below min_length")
    from rest_framework.exceptions import ValidationError
    try:
        field.run_validation(value)  # Every declared validator, not only the regex.
    except ValidationError as exc:
        raise UnsupportedAdapter(f"{name}: generated regex sample rejected: {exc.get_codes()}") from exc
    return value
