"""Size bounds for request fields that carry free-form JSON.

DRF's ``DictField`` and ``JSONField`` have no ``max_length``, so an unbounded body could be as wide as the
web server allows. ``MaxItemsValidator`` caps the number of keys (object), items (array) or characters
(string). Any other JSON value (number, boolean, null) has no size, so it passes; a field that needs a
shape beyond that must still validate it downstream.

It subclasses ``MaxLengthValidator`` so the ``max_length`` error code and the declared-limit census see it
like any other length bound, but, unlike the Django validator, never raises ``TypeError`` (a 500) for a
number sent to a JSON field.
"""
from django.core.validators import MaxLengthValidator


class MaxItemsValidator(MaxLengthValidator):
    def clean(self, value):
        return len(value) if isinstance(value, (dict, list, str)) else 0


class MaxUtf8BytesValidator(MaxLengthValidator):
    """Caps the UTF-8 encoded size, for text stored encrypted in a fixed-width column (ciphertext grows with bytes,
    not characters). Same ``max_length`` error code as a plain length bound."""
    def clean(self, value):
        # "surrogatepass": a lone surrogate must reach the surrogate validator as a 400, not raise here.
        return len(value.encode("utf-8", "surrogatepass")) if isinstance(value, str) else 0


# The largest secret (UTF-8 bytes) whose "fernet:" + Fernet token still fits a 200-character column:
# 7 + base64(57 + 16 * (n // 16 + 1)) <= 200  =>  n <= 79 (80 bytes need 211 characters).
FERNET_200_MAX_BYTES = 79
# The same bound for a 255-character column (platform SMTP settings): 128 bytes need 275 characters.
FERNET_255_MAX_BYTES = 127


def bounded_json_dict(max_keys, **kwargs):
    """A free-form JSON object: at most ``max_keys`` keys, every value any JSON bounded to 50,000 items/characters.

    DRF's bare ``DictField()`` child accepts anything unvalidated and unbounded; this is the same shape the
    contribution/kiosk answer maps already use, named once so a nested ``ListField(child=...)`` can reuse it.
    """
    from rest_framework import serializers
    return serializers.DictField(
        child=serializers.JSONField(allow_null=True, validators=[MaxItemsValidator(50000)]),
        validators=[MaxItemsValidator(max_keys)], **kwargs)
