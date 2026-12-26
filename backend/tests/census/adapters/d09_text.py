"""Exact declared text-validator contracts, including ModelSerializer usernames.

User inherits AbstractUser.username (UnicodeUsernameValidator + uniqueness).
StaffMembershipSerializer nests UserSerializer. DRF runs validators in declaration
order and accumulates their codes, so a maximum-length-first oracle is incorrect.
Unknown domain validators still fail; no validator is removed or mocked.
"""
from django.contrib.auth.validators import UnicodeUsernameValidator
from django.core import validators as v
from rest_framework.validators import UniqueValidator

from apps.core.input_bounds import MaxUtf8BytesValidator
from apps.encryption.crypto import is_envelope
from apps.encryption.look_alikes import ReservedText


def text_contract(field, label, value):
    expected = value.strip() if field.trim_whitespace else value
    errors = []
    for validator in field.validators:
        kind = type(validator)
        if kind is v.MaxLengthValidator:
            invalid = len(expected) > validator.limit_value
        elif kind is MaxUtf8BytesValidator:
            # 1290 sweep: bound encoded secret bytes; backend/apps/core/input_bounds.py:20,
            # backend/apps/admin_api/api_client_serializers_integrations.py:22,
            # backend/apps/admin_api/views_platform.py:27
            invalid = len(expected.encode("utf-8")) > validator.limit_value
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
                "apps.notifications.serializers_notices", "_web_link"):
            # 1290 sweep: a second invalid code for every hostile non-web URL;
            # backend/apps/notifications/serializers_notices.py:11
            invalid = bool(expected) and not expected.lower().startswith(("http://", "https://"))
        elif (getattr(validator, "__module__", ""), getattr(validator, "__name__", "")) == (
                "apps.accounts.account_names", "refuse_reserved_text"):
            # Refuses only text shaped like a stored encrypted value; backend/apps/accounts/account_names.py
            if is_envelope(expected):
                errors.append(ReservedText.code)
            continue
        elif (getattr(validator, "__module__", ""), getattr(validator, "__name__", "")) == (
                "apps.makerspaces.profile_validation", "validate_timezone"):
            errors.append("invalid_timezone")  # No corpus string names an IANA zone.
            continue
        else:
            raise AssertionError((field.field_name, "Missing domain-text oracle", kind))
        if invalid:
            errors.append(getattr(validator, "code", "invalid"))
    return expected, errors


def utf8_boundaries(field):
    for validator in field.validators:
        if type(validator) is MaxUtf8BytesValidator:
            limit = validator.limit_value
            at_limit = "\u00e9" * (limit // 2) + "a" * (limit % 2)
            yield "at-utf8-limit", at_limit
            yield "past-utf8-limit", at_limit + "a"
