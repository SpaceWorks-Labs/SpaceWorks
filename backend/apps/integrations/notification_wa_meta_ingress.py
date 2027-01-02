"""Compatibility adapter for authenticated Meta journal items."""
from django.utils.translation import gettext
from rest_framework.exceptions import ValidationError


def apply_item(configuration, request, index, item):
    """Compatibility import seam; there is no synchronous alternative writer."""
    from .notification_wa_meta_callbacks import items, verified_payload
    from .notification_wa_journal import accept_meta_item
    payload = verified_payload(configuration, request)
    if payload is None:
        raise ValidationError({"proof": gettext("Provider verification failed.")})
    batch = items(configuration, payload)
    if type(index) is not int or not 0 <= index < len(batch) or batch[index] != item:
        raise ValidationError({"proof": gettext("Invalid authenticated batch item.")})
    return accept_meta_item(configuration, batch[index])
