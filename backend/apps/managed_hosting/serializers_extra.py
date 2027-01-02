"""A second payment on a settled or void hosting invoice, and the press that refunds it."""
from rest_framework import serializers


class HostingExtraPaymentSerializer(serializers.Serializer):
    reference = serializers.CharField(max_length=200)
    method = serializers.CharField(read_only=True)
    amount_minor = serializers.IntegerField(read_only=True, allow_null=True)
    currency = serializers.CharField(read_only=True)
    refunded = serializers.BooleanField(read_only=True)
    pending = serializers.BooleanField(read_only=True, help_text="Sent, the provider has not finished it.")
    unconfirmed = serializers.BooleanField(
        read_only=True, help_text="Sent over an hour ago and the provider shows no refund so far; it may still arrive.")
    unreadable = serializers.BooleanField(
        read_only=True, help_text="Also unconfirmed: the provider could not be asked for a day.")
    partial = serializers.BooleanField(
        read_only=True, help_text="Part was refunded at the provider by hand; the rest is refunded there.")
    returned_minor = serializers.IntegerField(
        read_only=True, allow_null=True, help_text="With partial: the amount already sent back.")


class HostingExtraRefundSerializer(serializers.Serializer):
    reference = serializers.CharField(max_length=200)
