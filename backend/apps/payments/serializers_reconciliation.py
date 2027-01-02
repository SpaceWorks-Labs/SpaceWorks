from django.utils.translation import gettext
from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers
from apps.payments.constants import PAID_PAYMENT_STATUSES
from apps.payments.money_fields import MoneyField

from apps.payments.serializers_l5 import LedgerFlagsSerializer
from apps.payments.models import ManualSettlement, Payment, Refund
from apps.payments.subjects import subject_label


class RefundSerializer(serializers.ModelSerializer):
    class Meta:
        model = Refund
        fields = ("id", "amount", "currency", "status", "provider", "reason", "method", "reference", "refunded_at", "created_at", "settled_at", "amends", "corrected")
        read_only_fields = fields

    corrected = serializers.SerializerMethodField()

    def get_corrected(self, refund) -> bool:
        return hasattr(refund, "amended_by")


class StaffSettlementSerializer(serializers.ModelSerializer):
    """The receipt that currently stands for a charge settled at the desk.

    `corrected` says an earlier receipt was replaced through amend-settlement; the chain
    itself stays in the ledger and the audit log.
    """

    recorded_at = serializers.DateTimeField(source="created_at", read_only=True)
    corrected = serializers.SerializerMethodField()

    class Meta:
        model = ManualSettlement
        fields = ("id", "method", "reference", "received_at", "recorded_at", "corrected")
        read_only_fields = fields

    def get_corrected(self, receipt) -> bool:
        return receipt.amends_id is not None


def refunded_total(payment):
    """Use the list annotation, or prefetched succeeded lines for a single payment."""
    annotated = getattr(payment, "refunded_amount", None)
    if annotated is not None:
        return annotated
    return sum(
        (refund.amount for refund in payment.refunds.all() if refund.status == Refund.Status.SUCCEEDED
         and not hasattr(refund, "amended_by")),
        Decimal("0.00"),
    )


class LostAmountSerializer(serializers.Serializer):
    amount = MoneyField(max_digits=13, decimal_places=3)
    currency = serializers.CharField()


class PaymentReconciliationSerializer(serializers.ModelSerializer):
    due_state = serializers.SerializerMethodField()
    due_date = serializers.SerializerMethodField()
    subject_label = serializers.SerializerMethodField()
    refunded_amount = serializers.SerializerMethodField()
    refunds = RefundSerializer(many=True, read_only=True)
    refundable_balance = serializers.SerializerMethodField(help_text="The most a refund may be now; 0 when not paid.")
    lost_to_dispute = serializers.SerializerMethodField(
        help_text="What the bank already took back in a lost dispute; it is not in `refundable_balance`.")
    lost_in_other_currency = serializers.SerializerMethodField(
        help_text="Lost disputes in another currency: not subtracted, so staff check the provider first.")
    settlement = serializers.SerializerMethodField()
    ledger_flags = serializers.SerializerMethodField()
    # DEEP-UX-3: who owes it, so a staff ledger row names its payer and links to their member 360.
    member_id = serializers.IntegerField(read_only=True, allow_null=True)
    member_name = serializers.SerializerMethodField()

    class Meta:
        model = Payment
        fields = (
            "id",
            "subject_type",
            "subject_id",
            "subject_label",
            "member_id", "member_name",
            "status",
            "due_at", "due_date", "due_state",
            "amount",
            "currency",
            "refunded_amount",
            "refunds",
            "refundable_balance", "lost_to_dispute", "lost_in_other_currency",
            "settlement",
            "ledger_flags",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields

    def get_member_name(self, payment) -> str:
        member = payment.member
        return (member.display_name or member.username) if member else ""

    @extend_schema_field(LedgerFlagsSerializer())
    def get_ledger_flags(self, payment):
        from apps.payments.payment_rows_l5 import staff_flags
        return staff_flags(payment, self.context.get("payment_l5"))

    def get_due_state(self, payment) -> str:
        from apps.payments.due_dates import due_state
        return due_state(payment)

    def get_due_date(self, payment) -> str | None:
        from apps.makerspaces.local_time import to_local
        return to_local(payment.makerspace, payment.due_at).date().isoformat() if payment.due_at else None

    @extend_schema_field(StaffSettlementSerializer(allow_null=True))
    def get_settlement(self, payment):
        if payment.status != Payment.Status.PAID_OFFLINE:
            return None
        receipts = self.context.get("payment_settlements")
        receipt = (
            receipts.get(payment.pk)
            if receipts is not None
            else ManualSettlement.effective_for(payment)
        )
        return StaffSettlementSerializer(receipt).data if receipt is not None else None

    def get_subject_label(self, payment) -> str:
        return subject_label(
            payment,
            self.context.get("payment_subject_labels", {}),
        )

    @extend_schema_field(MoneyField(max_digits=13, decimal_places=3))
    def get_refundable_balance(self, payment):
        from apps.payments.refund_policy import row_balance
        return str(row_balance(payment) if payment.status in PAID_PAYMENT_STATUSES else Decimal("0.00"))

    @extend_schema_field(MoneyField(max_digits=13, decimal_places=3))
    def get_lost_to_dispute(self, payment):
        from apps.payments.refund_policy import lost_to_dispute
        return str(lost_to_dispute(payment))

    @extend_schema_field(LostAmountSerializer(many=True))
    def get_lost_in_other_currency(self, payment):
        from apps.payments.refund_policy import lost_in_other_currency
        return LostAmountSerializer(lost_in_other_currency(payment), many=True).data

    def get_refunded_amount(self, payment) -> Decimal:
        return refunded_total(payment)


class PaymentListFilterSerializer(serializers.Serializer):
    due_state = serializers.ChoiceField(choices=["overdue", "due_today", "upcoming"], required=False)
    for_recording = serializers.BooleanField(required=False, default=False)
    status = serializers.ChoiceField(choices=Payment.Status.choices, required=False)
    subject_type = serializers.ChoiceField(
        choices=Payment.SubjectType.choices, required=False
    )


class PaymentBulkActionSerializer(serializers.Serializer):
    ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1, max_value=9223372036854775807), allow_empty=False, max_length=1000
    )

    def validate_ids(self, value):
        if len(value) != len(set(value)):
            raise serializers.ValidationError(gettext("Payment IDs must be unique."))
        return value


class ManualSettlementSerializer(serializers.Serializer):
    """The receipt required to mark a charge paid offline.

    Method and received date are REQUIRED: the point of the ledger is that a settled
    charge can always say how and when the money arrived, and an optional field would
    quietly reproduce the bare boolean it replaces. `reference` stays optional because
    cash genuinely has none.
    """

    method = serializers.ChoiceField(choices=ManualSettlement.Method.choices)
    reference = serializers.CharField(
        max_length=64, required=False, allow_blank=True, default=""
    )
    received_at = serializers.DateTimeField()

    def validate_received_at(self, value):
        # A receipt dated in the future is an operator slip, not a record of money that
        # has already changed hands. Small tolerance for clock skew between devices.
        if value > timezone.now() + timedelta(minutes=5):
            raise serializers.ValidationError(gettext("A settlement cannot be received in the future."))
        return value


class PaymentBulkOfflineSerializer(PaymentBulkActionSerializer):
    settlement = ManualSettlementSerializer()


class PaymentOfflineSerializer(serializers.Serializer):
    settlement = ManualSettlementSerializer()


class SeatIdsField(serializers.ListField):
    """Ticket orders: which places a refund is for; an empty list says none of them."""

    def __init__(self, **kwargs):
        super().__init__(**{"child": serializers.IntegerField(min_value=1), "required": False, "allow_null": True,
                            "max_length": 500, "help_text": (
                                "Ticket orders only: the places the money is for, empty for none (an add-on, a gesture). "
                                "Needed when it cannot be known: 409 refund_place_required lists the places."), **kwargs})


class PaymentRefundRequestSerializer(serializers.Serializer):
    amount = MoneyField(
        max_digits=13, decimal_places=3, min_value=Decimal("0.001")
    )
    reason = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")
    seat_ids = SeatIdsField()


class PaymentListResponseSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = PaymentReconciliationSerializer(many=True)
