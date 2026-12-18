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
