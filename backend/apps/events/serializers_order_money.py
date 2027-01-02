"""One order for the event team, with what each of its places cost, got back and is still owed."""

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.payments.constants import PAID_PAYMENT_STATUSES
from apps.payments.money_fields import MoneyField

from .serializers_ticketing_staff import StaffOrderSerializer


class PlaceMoneySerializer(serializers.Serializer):
    seat_id = serializers.IntegerField()
    price = MoneyField(max_digits=13, decimal_places=3)
    returned = MoneyField(max_digits=13, decimal_places=3, help_text="Paid back or waiting for a decision for this place.")
    owed = MoneyField(max_digits=13, decimal_places=3, help_text="What a refund case would open with if it was given back now.")
    unknown = MoneyField(max_digits=13, decimal_places=3, help_text="Money of this order that went back without a place named.")


class StaffOrderDetailSerializer(StaffOrderSerializer):
    place_money = serializers.SerializerMethodField()

    class Meta(StaffOrderSerializer.Meta):
        fields = (*StaffOrderSerializer.Meta.fields, "place_money")
        read_only_fields = fields

    @extend_schema_field(PlaceMoneySerializer(many=True))
    def get_place_money(self, obj):
        from .orders_money_back import owed_for
        from .orders_returned import returned
        from .place_money import place_charged
        payment = self._payment(obj)
        if obj.status != obj.Status.PAID or obj.total <= 0 or payment is None or payment.status not in PAID_PAYMENT_STATUSES:
            return []
        back = returned(obj, payment)
        rows = [{"seat_id": seat.pk, "price": place_charged(seat, payment)[1], "returned": back.of(seat.pk),
                 "owed": owed_for(seat, payment), "unknown": back.unknown}
                for seat in obj.seats.all() if seat.status == seat.Status.UNCLAIMED]
        return PlaceMoneySerializer(rows, many=True).data
