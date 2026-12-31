"""Shapes of the staff's guest-pass invitations: the desk sees the typed address, the person sees the offer."""
from decimal import Decimal

from drf_spectacular.utils import extend_schema_serializer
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


# Its own name in the API description: accounts has a StaffInvitationSerializer too, and one would replace the other there.
@extend_schema_serializer(component_name="GuestPassStaffInvitation")
class StaffInvitationSerializer(_InvitationBase):
    email = serializers.CharField(help_text="As staff typed it. It does not say whether the address has an account.")
    created_at = serializers.DateTimeField()
    blocked_by = serializers.ChoiceField(
        choices=["", "sponsor", "sender"], default="", read_only=True,
        help_text="Empty while the guest can accept. Otherwise who no longer qualifies: the sponsor named, or the staff "
                  "member who sent it. The guest does not see such an offer; take it back and invite them again.")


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


class GuestInvitationAcceptSerializer(serializers.Serializer):
    """The offer as the person read it. A different one now answers 409 `offer_changed`."""

    amount = serializers.DecimalField(max_digits=12, decimal_places=3, min_value=0, required=False, default=Decimal(0),
                                      help_text="The price they were shown. Without it: free.")
    currency = serializers.CharField(max_length=3, required=False, allow_blank=True, default="")
    product_name = serializers.CharField(max_length=200, required=False, allow_blank=True)


class GuestOfferChangedSerializer(serializers.Serializer):
    code = serializers.CharField()
    detail = serializers.CharField()
    offer = GuestInvitationSerializer()


class StaffInvitedSerializer(serializers.Serializer):
    detail = serializers.CharField()
    invitation = StaffInvitationSerializer()
