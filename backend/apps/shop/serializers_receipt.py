"""The shop receipt and its delivery by email (re-exported by `serializers_staff`)."""

from rest_framework import serializers

from apps.payments.money import MONEY
from apps.payments.money_fields import MoneyField


class ShopReceiptLineSerializer(serializers.Serializer):
    label = serializers.CharField()
    sku = serializers.CharField(allow_blank=True)
    quantity = serializers.IntegerField()
    unit_amount = MoneyField(**MONEY)
    discount_amount = MoneyField(**MONEY)
    line_total = MoneyField(**MONEY)
    hsn_code = serializers.CharField(allow_blank=True)
    tax_rate_bps = serializers.IntegerField(allow_null=True)
    tax_amount = MoneyField(**MONEY, allow_null=True)


class ShopReceiptSerializer(serializers.Serializer):
    order_id = serializers.IntegerField()
    space_name = serializers.CharField()
    supplier_gstin = serializers.CharField(allow_blank=True)
    document_number = serializers.CharField(allow_blank=True)
    document_title = serializers.CharField(allow_blank=True)
    issued_at = serializers.DateTimeField(allow_null=True)
    space_timezone = serializers.CharField(required=False, allow_blank=True, help_text="Dates print on this clock.")
    buyer_name = serializers.CharField(allow_blank=True)
    pickup_code = serializers.CharField()
    channel = serializers.CharField()
    currency = serializers.CharField()
    lines = ShopReceiptLineSerializer(many=True)
    subtotal = MoneyField(**MONEY)
    discount_total = MoneyField(**MONEY)
    tax_total = MoneyField(**MONEY)
    total = MoneyField(**MONEY)
    #: False when the tax was added on top of the subtotal (line-web-04a-r3 F5); absent from older payloads.
    tax_inclusive = serializers.BooleanField(required=False)
    waived = serializers.BooleanField(required=False, help_text="Settled by a waiver: nothing was charged.")
    status = serializers.CharField()
    paid = serializers.BooleanField()
    method = serializers.CharField(allow_blank=True)
    notes = serializers.ListField(child=serializers.CharField())


class ShopReceiptEmailSerializer(serializers.Serializer):
    email = serializers.EmailField(required=False, allow_blank=True, max_length=254)
    confirm_other_address = serializers.BooleanField(
        required=False, default=False, help_text="Needed to send to an address that is not the order's own.")


class ShopReceiptDeliverySerializer(serializers.Serializer):
    sent = serializers.BooleanField()
    reason = serializers.ChoiceField(
        choices=["email_off", "address_blocked", "limit_reached", "opted_out", "failed", "already_sent"],
        allow_blank=True)
    sent_at = serializers.DateTimeField(required=False, help_text="With already_sent: when it went.")
