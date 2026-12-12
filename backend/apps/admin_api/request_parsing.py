"""Object-body validation for views that read fields outside a serializer."""

from django.utils.translation import gettext
from rest_framework.exceptions import ValidationError


def require_object(data, field, message=None):
    """Return the parsed body, or reject its shape using the route's field key."""
    if not isinstance(data, dict):
        raise ValidationError({field: [message if message is not None else gettext("Expected an object.")]})
    return data
