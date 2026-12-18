"""A same-origin relative `next` path for the social sign-in start (0.12.0).

Only an absolute-path reference is accepted ("/members/loans?tab=open"): no scheme, host,
protocol-relative `//`, backslash, control character or fragment-smuggling form, so the value
echoed back by the callback can never become an open redirect.
"""
from urllib.parse import unquote, urljoin, urlsplit

from django.utils.translation import gettext
from rest_framework import serializers

MAX_NEXT_LENGTH = 512


def validate_next_path(value):
    value = (value or "").strip()
    if not value:
        return ""
    decoded = unquote(value)
    try:
        parsed = urlsplit(value)
        path = unquote(parsed.path).replace("?", "%3F").replace("#", "%23")
        # Removing dot segments must not produce a protocol-relative path when reused.
        normalized_path = urlsplit(urljoin("https://localhost/", path)).path
    except ValueError:
        parsed, normalized_path = None, ""
    bad = (
        len(value) > MAX_NEXT_LENGTH
        or not value.startswith("/")
        or value.startswith("//")
        or "\\" in value or "\\" in decoded
        or decoded.startswith("//")
        or any(ord(ch) < 32 or ord(ch) == 127 for ch in decoded)
        or parsed is None or parsed.scheme or parsed.netloc
        or normalized_path.startswith("//")
    )
    if bad:
        raise serializers.ValidationError(gettext("Use a path on this site, such as /dashboard."))
    return value


class NextPathField(serializers.CharField):
    """Optional `next`, stored as `next_path` so the Python keyword-ish name never leaks."""

    def __init__(self, **kwargs):
        kwargs.setdefault("required", False)
        kwargs.setdefault("allow_blank", True)
        kwargs.setdefault("max_length", MAX_NEXT_LENGTH)
        kwargs.setdefault("source", "next_path")
        kwargs.setdefault("help_text", "Optional same-origin relative path the callback returns after sign-in.")
        super().__init__(**kwargs)

    def to_internal_value(self, data):
        return validate_next_path(super().to_internal_value(data))
