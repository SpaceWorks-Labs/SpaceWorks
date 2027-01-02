"""Closed-input field types shared by the reimbursement serializers."""
from django.utils.translation import gettext
from rest_framework import serializers
from apps.payments.currencies import normalize_supported_currency


class ClosedSerializer(serializers.Serializer):
    def to_internal_value(self, data):
        if not isinstance(data, dict) or set(data) - set(self.fields):
            raise serializers.ValidationError({"code": "invalid_fields"})
        return super().to_internal_value(data)


class StrictInteger(serializers.IntegerField):
    def to_internal_value(self, value):
        if type(value) is not int:
            self.fail("invalid")
        return super().to_internal_value(value)


class Currency(serializers.CharField):
    def to_internal_value(self, value):
        try:
            return normalize_supported_currency(value)
        except ValueError:
            raise serializers.ValidationError(gettext("Unsupported currency.")) from None
