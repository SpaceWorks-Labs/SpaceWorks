"""Exact declared text-validator contracts, including ModelSerializer usernames.

User inherits AbstractUser.username (UnicodeUsernameValidator + uniqueness).
StaffMembershipSerializer nests UserSerializer. DRF runs validators in declaration
order and accumulates their codes, so a maximum-length-first oracle is incorrect.
Unknown domain validators still fail; no validator is removed or mocked.
"""
from django.contrib.auth.validators import UnicodeUsernameValidator
from django.core import validators as v
from rest_framework.validators import UniqueValidator


def text_contract(field, label, value):
    expected = value.strip() if field.trim_whitespace else value
    errors = []
    for validator in field.validators:
        kind = type(validator)
        if kind is v.MaxLengthValidator:
            invalid = len(expected) > validator.limit_value
        elif kind is v.MinLengthValidator:
            invalid = len(expected) < validator.limit_value
        elif kind is v.ProhibitNullCharactersValidator:
            invalid = "\x00" in expected
        elif kind.__module__ == "rest_framework.validators" and kind.__name__ == "ProhibitSurrogateCharactersValidator":
            invalid = any(0xD800 <= ord(char) <= 0xDFFF for char in expected)
        elif kind in {v.EmailValidator, v.URLValidator}:
            # Every member of TEXT_CORPUS is invalid for these two wire formats.
            invalid = True
        elif kind in {v.RegexValidator, UnicodeUsernameValidator}:
            invalid = bool(validator.regex.search(expected)) == validator.inverse_match
        elif kind is UniqueValidator:
            # Assert a concrete fixture precondition. run_validation below still
            # executes the real validator; no duplicate is silently accepted.
            source = field.source_attrs[-1]
            # PostgreSQL text cannot contain NUL: no stored value can collide.
            # Do not crash this oracle while constructing a DB query. The actual
            # run_validation remains unmodified and can expose a product error.
            if "\x00" not in expected:
                assert not validator.queryset.filter(**{source + "__" + validator.lookup: expected}).exists()
            invalid = False
        elif (getattr(validator, "__module__", ""), getattr(validator, "__name__", "")) == (
                "apps.events.venue", "validate_map_url"):
            invalid = True  # venue.py requires HTTPS; all six corpus strings fail.
        elif (getattr(validator, "__module__", ""), getattr(validator, "__name__", "")) == (
                "apps.makerspaces.profile_validation", "validate_timezone"):
            errors.append("invalid_timezone")  # No corpus string names an IANA zone.
            continue
        else:
            raise AssertionError((field.field_name, "Missing domain-text oracle", kind))
        if invalid:
            errors.append(getattr(validator, "code", "invalid"))
    return expected, errors
