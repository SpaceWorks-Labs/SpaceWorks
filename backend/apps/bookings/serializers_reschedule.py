from django.utils.translation import gettext
from rest_framework import serializers


class BookingRescheduleSerializer(serializers.Serializer):
    starts_at = serializers.DateTimeField()
    ends_at = serializers.DateTimeField()
    price_confirmation = serializers.RegexField(
        r"^[0-9a-f]{64}$", required=False,
        help_text="Digest from a 409 `price_changed` answer that carries `confirmation`.")

    def validate(self, values):
        if values['ends_at'] <= values['starts_at']:
            raise serializers.ValidationError({'ends_at': gettext('End must be after start.')})
        return values
