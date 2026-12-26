"""Refund case and refund policy shapes for staff, and the member's narrow view."""

from decimal import Decimal

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers
from apps.payments.money_fields import MoneyField

from apps.payments.models import RefundCase
from apps.payments.serializers_reconciliation import RefundSerializer, SeatIdsField
from apps.payments.serializers_refunds_offline import ManualRefundReceiptSerializer
from apps.payments.subjects import subject_label


class RefundCasePaymentSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    subject_type = serializers.CharField()
    subject_label = serializers.CharField()
    status = serializers.CharField()
    amount = MoneyField(max_digits=13, decimal_places=3)
    currency = serializers.CharField()
    member_name = serializers.CharField(allow_blank=True)


class RefundCaseSerializer(serializers.ModelSerializer):
    payment = serializers.SerializerMethodField()
    refund = RefundSerializer(read_only=True, allow_null=True)
    refundable_balance = serializers.SerializerMethodField()
    lost_to_dispute = serializers.SerializerMethodField(
        help_text="What the bank already took back in a lost dispute; it is not in `refundable_balance`.")
    #: Lane L24: a price-difference case is decided by the Space Manager or a finance admin.
    needs_finance_approval = serializers.SerializerMethodField()

    class Meta:
        model = RefundCase
        fields = ("id", "payment", "kind", "area", "reason_code", "member_reason", "due_amount",
                  "policy_snapshot", "status", "approved_amount", "decision_note", "refund",
                  "refundable_balance", "lost_to_dispute", "needs_finance_approval", "created_at", "decided_at")
        read_only_fields = fields

    @extend_schema_field(RefundCasePaymentSerializer)
    def get_payment(self, case):
        payment, member = case.payment, case.payment.member
        name = (member.display_name or member.get_full_name() or member.username) if member else ""
        return RefundCasePaymentSerializer({
            "id": payment.pk, "subject_type": payment.subject_type,
            "subject_label": subject_label(payment, self.context.get("payment_subject_labels", {})),
            "status": payment.status, "amount": payment.amount, "currency": payment.currency,
            "member_name": name,
        }).data

    @extend_schema_field(serializers.BooleanField())
    def get_needs_finance_approval(self, case) -> bool:
        from apps.payments.price_drop.approval import needs_finance_approval
        return needs_finance_approval(case)

    @extend_schema_field(MoneyField(max_digits=13, decimal_places=3))
    def get_refundable_balance(self, case):
        # Read from the prefetched refund lines (`refund_case_access.with_case_rows`), so
        # a page of cases costs no query per row. Same rule as `Refund.counted_total`.
        from apps.payments.models import Refund
        from apps.payments.refund_policy import case_capture, lost_to_dispute, refund_capture_keys, refund_principal

        capture = case_capture(case)
        if case.separate_capture and capture is None:
            return "0.00"
        anchors = refund_capture_keys(case.payment, capture)
        counted = sum((row.amount for row in case.payment.refunds.all()
                       if row.status in Refund.COUNTED_STATUSES and not hasattr(row, "amended_by")
                       and row.capture_payment_key in anchors), Decimal("0.00"))
        lost = lost_to_dispute(case.payment) if capture is None else Decimal("0.00")
        return str(max(refund_principal(case.payment, capture) - counted - lost, Decimal("0.00")))

    @extend_schema_field(MoneyField(max_digits=13, decimal_places=3))
    def get_lost_to_dispute(self, case):
        from apps.payments.refund_policy import lost_to_dispute
        return str(Decimal("0.00") if case.separate_capture else lost_to_dispute(case.payment))


class RefundCaseListResponseSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = RefundCaseSerializer(many=True)
    bulk_keep_membership = serializers.BooleanField()


class RefundCaseFilterSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=RefundCase.Status.choices, required=False)
    area = serializers.ChoiceField(choices=RefundCase.Area.choices, required=False)
    kind = serializers.ChoiceField(choices=RefundCase.Kind.choices, required=False)
    # persona-fx-events F10: one event's cases, through each case's subject (registration or order).
    event_id = serializers.IntegerField(min_value=1, required=False)


class RefundCaseApproveSerializer(serializers.Serializer):
    # Omitted: the case's due amount, re-clamped to the live refundable balance.
    amount = MoneyField(max_digits=13, decimal_places=3, min_value=Decimal("0.001"), required=False)
    reason = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")
    note = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")
    # Required for a charge settled offline: the money goes back in person.
    receipt = ManualRefundReceiptSerializer(required=False)
    # X21 (L4): approving a membership refund ends the term it paid for unless staff tick this.
    keep_membership = serializers.BooleanField(required=False, default=False)
    # Parity C18 (behind `events.refund_cancels_tickets`): also cancel the event tickets this charge paid for.
    cancel_tickets = serializers.BooleanField(required=False, default=False)
    seat_ids = SeatIdsField()


class RefundCaseDeclineSerializer(serializers.Serializer):
    note = serializers.CharField(max_length=500)


class MemberRefundCaseSerializer(serializers.ModelSerializer):
    """The payer sees where their refund stands and why -- nothing staff-internal."""

    withdrawable = serializers.SerializerMethodField()

    class Meta:
        model = RefundCase
        fields = ("id", "kind", "status", "decision_note", "withdrawable", "created_at", "decided_at")
        read_only_fields = fields

    def get_withdrawable(self, case) -> bool:
        return case.kind == RefundCase.Kind.REQUEST and case.status == RefundCase.Status.OPEN


class MemberRefundRequestSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=500)
