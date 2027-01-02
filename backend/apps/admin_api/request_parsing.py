"""Shared request boundary parsing helpers."""

from django.utils.translation import gettext
from rest_framework.exceptions import ValidationError


def request_media_type(request):
    return (request.content_type or "").split(";", 1)[0].strip().lower()


def require_object(data, field, message=None):
    """Return the parsed body, or reject its shape using the route's field key."""
    if not isinstance(data, dict):
        raise ValidationError({field: [message if message is not None else gettext("Expected an object.")]})
    return data


def readable_data(request):
    """The parsed body of an unsigned or not yet verified callback, or ``None`` when it cannot be read.

    Every way a body can be unreadable (bad JSON, bad bytes, too many fields) is the sender's fault and must look
    like a wrong signature; a different answer would tell which spaces have the channel set up (aud-security F8, R4).
    """
    from django.core.exceptions import SuspiciousOperation
    from rest_framework.exceptions import APIException

    try:
        return request.data
    except (APIException, SuspiciousOperation, ValueError):
        return None
