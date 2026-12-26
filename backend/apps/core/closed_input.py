"""How a serializer that checks the raw body itself reports a refusal of the whole body."""
from rest_framework import serializers
from rest_framework.settings import api_settings


def refuse_body(serializer, message):
    """Refuse the whole input of ``serializer`` from its ``to_internal_value``.

    DRF builds ``serializer.errors`` as an object, so a plain text error raised at the top level crashes there and
    the caller gets a 500 instead of the 400. Inside a parent the text is right: DRF files it under the field name.
    """
    if serializer.parent is None:
        raise serializers.ValidationError({api_settings.NON_FIELD_ERRORS_KEY: [message]})
    raise serializers.ValidationError(message)
