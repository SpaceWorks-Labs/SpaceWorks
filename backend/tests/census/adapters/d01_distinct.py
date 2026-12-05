"""Distinct list entries for sized ListField boundaries (D01 round 5).

Many id/slug/permission lists are refused with "must be unique/distinct" (their own ``validate_<field>``), so the
N and N+1 sized probes - which repeated ONE child sample - never reached the length bound. A bounded list of plain
integers or plain strings is sampled with N different members instead. Children with any other validator, choice
or format are left to their own domain seed (never guessed), and an impossible request (more members than the
child's range allows) returns None so the caller keeps the original repeated sample.
"""
from django.core.validators import MaxLengthValidator, MinLengthValidator, ProhibitNullCharactersValidator
from rest_framework import serializers as s

from rest_framework.validators import ProhibitSurrogateCharactersValidator

PLAIN_TEXT_VALIDATORS = (MaxLengthValidator, MinLengthValidator, ProhibitNullCharactersValidator,
                         ProhibitSurrogateCharactersValidator)
DIGITS = "0123456789abcdefghijklmnopqrstuvwxyz"


def token(number):
    out = ""
    while True:
        number, rest = divmod(number, len(DIGITS))
        out = DIGITS[rest] + out
        if not number:
            return out


def _distinct_entries(child, sample, size):
    """Entries of a nested serializer list that differ in their first identifier-like field (``operation_id``)."""
    from copy import deepcopy
    from uuid import UUID
    for name, field in child.fields.items():
        if field.read_only or name not in sample or not (
                name in ("id", "key", "slot", "locale") or name.endswith(("_id", "_uuid")) or type(field) is s.EmailField):
            continue
        if name == "key" and type(field) in (s.SlugField, s.RegexField) and isinstance(sample[name], str):
            # A slug-like key (judging criterion key): same leading letter, distinct short suffix, within its length.
            values = [sample[name][:1] + token(index) for index in range(size)]
            if any(field.max_length and len(value) > field.max_length for value in values):
                continue
        elif type(field) is s.EmailField and isinstance(sample[name], str):
            values = [f"u{token(index)}@a.co" for index in range(size)]
        elif type(field) is s.UUIDField and isinstance(sample[name], (str, UUID)):
            base = int(UUID(str(sample[name])))
            values = [str(UUID(int=base ^ index)) for index in range(size)]  # low bits only: version/variant intact
        else:
            values = distinct_items(field, sample[name], size)
        if values is None:
            continue
        entries = [deepcopy(sample) for _ in range(size)]
        for entry, value in zip(entries, values):
            entry[name] = value
        return entries
    return None


def distinct_items(child, sample, size):
    if size < 2:
        return None
    if isinstance(child, s.Serializer) and isinstance(sample, dict):
        return _distinct_entries(child, sample, size)
    if type(child) is s.IntegerField and isinstance(sample, int) and not isinstance(sample, bool):
        high = child.max_value
        if high is None or sample + size - 1 <= high:
            return [sample + index for index in range(size)]
        low = child.min_value
        if low is None or sample - size + 1 >= low:
            return [sample - index for index in range(size)]
        return None
    if type(child) is s.ChoiceField:
        # A list of choices with a distinctness rule (permissions): N different members, never a repeated one.
        keys = list(child.choices)
        return sorted(keys[:size]) if size <= len(keys) else None  # a validate_ rule may sort; sorted is stable
    plain = (type(child) is s.CharField and isinstance(sample, str)
             and all(isinstance(validator, PLAIN_TEXT_VALIDATORS) for validator in child.validators))
    if plain and len(token(size - 1)) <= len(sample):
        return ["x" * (len(sample) - len(token(index))) + token(index) for index in range(size)]
    return None
