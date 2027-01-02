"""Strict inputs for edits, moves and resource duplication."""

from django.utils.translation import gettext
from rest_framework import serializers
from apps.core.input_bounds import MaxItemsValidator

from .serializers_reservation import BookingAdminSerializer


class PriceLeftStandingSerializer(serializers.Serializer):
    old_price = serializers.CharField()
    new_price = serializers.CharField()
    currency = serializers.CharField()


class BookingTimeResultSerializer(BookingAdminSerializer):
    price_left_standing = PriceLeftStandingSerializer(
        required=False, help_text="Present when the move kept the old charge: paid, or possibly being paid.")

    class Meta(BookingAdminSerializer.Meta):
        fields = (*BookingAdminSerializer.Meta.fields, "price_left_standing")


class StrictInputSerializer(serializers.Serializer):
    def to_internal_value(self, data):
        if isinstance(data, dict) and set(data) - set(self.fields):
            raise serializers.ValidationError({key: "Unexpected field." for key in sorted(set(data) - set(self.fields))})
        return super().to_internal_value(data)


class BookingDetailsInputSerializer(StrictInputSerializer):
    note = serializers.CharField(max_length=5000, allow_blank=True, required=False)
    custom_answers = serializers.JSONField(allow_null=True, required=False, validators=[MaxItemsValidator(200)])

    def validate(self, attrs):
        if not attrs:
            raise serializers.ValidationError(gettext("Provide a note or custom answers."))
        return attrs


class BookingTimeInputSerializer(StrictInputSerializer):
    starts_at = serializers.DateTimeField()
    ends_at = serializers.DateTimeField()
    price_confirmation = serializers.CharField(
        required=False, allow_blank=False, max_length=128,
        help_text="Digest from a 409 `price_changed` answer: required when the move changes the price or the "
                  "plan term the included hours come from, or needs more included hours than the booking held.")

    def validate(self, attrs):
        if attrs["ends_at"] <= attrs["starts_at"]:
            raise serializers.ValidationError({"ends_at": gettext("End time must be after start time.")})
        return attrs


class BookingCloneInputSerializer(StrictInputSerializer):
    copy_booking_rules = serializers.BooleanField(default=False, required=False)
