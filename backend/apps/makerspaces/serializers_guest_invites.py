"""Shapes of the staff's guest-pass invitations: the desk sees the typed address, the person sees the offer."""
from rest_framework import serializers

from apps.makerspaces.serializers_community import user_name
from apps.payments.money import minor_unit_exponent


class _InvitationBase(serializers.Serializer):
    id = serializers.IntegerField()
    day = serializers.DateField()
    valid_until = serializers.DateTimeField()
    sponsor_name = serializers.SerializerMethodField()
    product_name = serializers.SerializerMethodField()

    def get_product_name(self, row) -> str:
        return row.product.name if row.product_id else ""

    def get_sponsor_name(self, row) -> str:
        return user_name(row.sponsor)


class StaffInvitationSerializer(_InvitationBase):
    email = serializers.CharField(help_text="As staff typed it. It does not say whether the address has an account.")
    created_at = serializers.DateTimeField()


class GuestInvitationSerializer(_InvitationBase):
    amount = serializers.SerializerMethodField(help_text="What a day pass costs; 0 when it is free.")
    currency = serializers.SerializerMethodField()

    def get_sponsor_name(self, row) -> str:
        return user_name(row.sponsor, include_username=False)

    def get_currency(self, row) -> str:
        if not row.product_id:
            return ""
        from apps.payments.models import MakerspacePaymentSettings
        return row.product.currency or MakerspacePaymentSettings.for_makerspace(row.makerspace).default_currency

    def get_amount(self, row) -> str:
        if not row.product_id or not row.product.amount:
            return "0"
        return format(row.product.amount, f".{minor_unit_exponent(self.get_currency(row))}f")


class StaffInvitedSerializer(serializers.Serializer):
    detail = serializers.CharField()
    invitation = StaffInvitationSerializer()
