from decimal import Decimal

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers
from apps.payments.money_fields import MoneyField

from apps.payments.models import Payment
from apps.payments.subjects import subject_label
from apps.payments.serializers_reconciliation import refunded_total
from apps.payments.serializers_refund_cases import MemberRefundCaseSerializer
from apps.payments.serializers_l5 import OfflineCollectionSerializer
from apps.payments.constants import PAID_PAYMENT_STATUSES


class MemberSettlementSerializer(serializers.Serializer):
    """The receipt for a charge staff settled in person, shown back to the payer."""

    method = serializers.CharField()
    received_at = serializers.DateTimeField()
    reference = serializers.CharField()


class MemberRefundSerializer(serializers.Serializer):
    """Money sent back on the member's own charge. Never names the staff member."""

    amount = MoneyField(max_digits=13, decimal_places=3)
    currency = serializers.CharField()
    status = serializers.CharField()
    reason = serializers.CharField()
    settled_at = serializers.DateTimeField(allow_null=True)
    method = serializers.CharField(allow_blank=True)
    reference = serializers.CharField(allow_blank=True)
    refunded_at = serializers.DateTimeField(allow_null=True)


class MemberPaymentSerializer(serializers.ModelSerializer):
    due_state = serializers.SerializerMethodField()
    due_date = serializers.SerializerMethodField()
    subject_label = serializers.SerializerMethodField()
    checkout_url = serializers.SerializerMethodField()
    online_payment_available = serializers.SerializerMethodField()
    continue_in_app = serializers.SerializerMethodField()
    # Why nobody can pay this open charge now; blank when it can be paid.
    not_payable_reason = serializers.SerializerMethodField()
    # Such a charge whose money is already on its way is still counted as owed, as every total does.
    still_owed = serializers.SerializerMethodField()
    settlement = serializers.SerializerMethodField()
    # The receipt for money sent back. `Refund.reason` was always meant to be shown on
    # the receipt, yet the payer had no way to see that a refund existed at all.
    refunded_amount = serializers.SerializerMethodField()
    refunds = serializers.SerializerMethodField()
    # The latest refund case and whether asking for one is possible now. Status and the
    # staff decision note only -- never the policy figures or who decided.
    refund_case = serializers.SerializerMethodField()
    refund_requestable = serializers.SerializerMethodField()
    # Lane L5: UPI QR details, offline instructions and the payer's own claim.
    offline_collection = serializers.SerializerMethodField()

    class Meta:
        model = Payment
        # `amount` and `currency` are the member's OWN debt. They were staff-private
        # while a Stripe link always carried the figure; with cash settlement the payer
        # has no other way to learn what to bring to the desk, so withholding it made
        # the charge unpayable. The queryset is already scoped to this member.
        fields = (
            "id", "subject_type", "subject_label", "status", "amount", "currency",
            "due_at", "due_date", "due_state",
            "checkout_url", "online_payment_available", "continue_in_app", "not_payable_reason", "still_owed",
            "settlement",
            "refunded_amount", "refunds", "refund_case", "refund_requestable", "created_at",
            "method_label", "offline_collection",
        )

    @extend_schema_field(OfflineCollectionSerializer())
    def get_offline_collection(self, payment):
        from apps.payments.payment_rows_l5 import offline_collection
        return offline_collection(payment, self.context.get("payment_offline"))

    def _cases(self, payment):
        # Prefetched by the member history view; newest first by model ordering.
        return list(payment.refund_cases.all())

    @extend_schema_field(MemberRefundCaseSerializer(allow_null=True))
    def get_refund_case(self, payment):
        cases = self._cases(payment)
        return MemberRefundCaseSerializer(cases[0]).data if cases else None

    def get_refund_requestable(self, payment) -> bool:
        from apps.payments.models import Refund, RefundCase
        if payment.status not in PAID_PAYMENT_STATUSES or self.context.get("former_member"):
            return False
        if payment.subject_type == Payment.SubjectType.LOAN_DEPOSIT:
            return False
        from apps.payments.refund_policy import refund_principal

        cases = self._cases(payment)
        if any(not case.separate_capture and case.status in RefundCase.ACTIVE_STATUSES
               and (case.kind == RefundCase.Kind.REQUEST or case.requested_by_id) for case in cases):
            return False
        counted = sum((row.amount for row in payment.refunds.all()
                       if row.status in Refund.COUNTED_STATUSES and not hasattr(row, "amended_by")
                       and not row.capture_payment_key), Decimal("0.00"))
        return counted < refund_principal(payment)

    def get_refunded_amount(self, payment) -> Decimal:
        return refunded_total(payment)

    @extend_schema_field(MemberRefundSerializer(many=True))
    def get_refunds(self, payment):
        return MemberRefundSerializer([row for row in payment.refunds.all() if not hasattr(row, "amended_by")], many=True).data

    def get_due_state(self, payment) -> str:
        from apps.payments.due_dates import due_state
        return due_state(payment)

    def get_due_date(self, payment) -> str | None:
        from apps.makerspaces.local_time import to_local
        return to_local(payment.makerspace, payment.due_at).date().isoformat() if payment.due_at else None

    def get_subject_label(self, payment) -> str:
        labels = self.context.get("payment_subject_labels", {})
        return subject_label(payment, labels)

    def _cancelled_pending_subject(self, payment):
        from apps.payments.checkout_subject import subject_is_cancelled

        if payment.status != Payment.Status.PENDING:
            return False
        known = self.context.get("cancelled_pending_payment_ids")
        if known is not None:
            return payment.pk in known
        cancelled = self.context.setdefault("payment_cancelled_subjects", {})
        if payment.pk not in cancelled:
            cancelled[payment.pk] = subject_is_cancelled(payment)
        return cancelled[payment.pk]

    def get_checkout_url(self, payment) -> str:
        # Either rail: a Razorpay link lives only in the generic column, and reading the
        # Stripe one alone hid every live Razorpay link from the member who owed it.
        from apps.payments.checkout_coordination import settlement_in_progress
        from apps.payments.checkout_expiry import live_checkout_url

        if self.get_continue_in_app(payment):
            return ""
        live = live_checkout_url(payment)
        # Payments audit 0.12.0 (D-6): while an "I paid" claim or a maker-checker proposal
        # is open, a still-live page would take a second payment of the same debt.
        return "" if live and (self._cancelled_pending_subject(payment) or settlement_in_progress(payment)) else live

    def get_online_payment_available(self, payment) -> bool:
        """Whether offering to pay online is honest for this charge.

        Resolved once per makerspace by the view and passed in: doing it per row would
        re-read settings and credentials for every charge in the list. Falls back to a
        live check only when a caller has not supplied it.
        """
        from apps.payments.availability import online_payments_enabled_for

        if (self.get_continue_in_app(payment) and not self.context.get("native_session")
                or self._cancelled_pending_subject(payment)):
            return False
        rails = self.context.get("payment_rails")
        if rails is not None:
            # Keyed by (owning makerspace, subject type): both decide the answer, and a
            # member list can mix charges owned by different spaces.
            key = (payment.makerspace_id, payment.subject_type)
            if key in rails:
                return bool(rails[key])
        return online_payments_enabled_for(payment)

    def get_continue_in_app(self, payment) -> bool:
        return (payment.status == Payment.Status.PENDING
                and payment.online_rail == Payment.OnlineRail.NATIVE_PAYMENT_INTENT
                and payment.pk not in self._unplaced())

    def _unplaced(self):
        return (self.context.get("payment_offline") or {}).get("unplaced", {})

    def get_not_payable_reason(self, payment) -> str:
        reason = self._unplaced().get(payment.pk, "")
        if reason or payment.pk not in self.context.get("uncollectable_payment_ids", ()):
            return reason
        from apps.payments.outstanding import closed_text
        return closed_text(payment)

    def get_still_owed(self, payment) -> bool:
        # Only meaningful where the view said which charges are dead.
        dead = self.context.get("uncollectable_payment_ids")
        return dead is not None and payment.pk not in dead and payment.pk in self._unplaced()

    @extend_schema_field(MemberSettlementSerializer(allow_null=True))
    def get_settlement(self, payment):
        if payment.status != Payment.Status.PAID_OFFLINE:
            return None
        receipts = self.context.get("payment_settlements")
        receipt = (
            receipts.get(payment.pk)
            if receipts is not None
            else _effective_settlement(payment)
        )
        if receipt is None:
            return None
        return MemberSettlementSerializer(receipt).data


def _effective_settlement(payment):
    from apps.payments.models import ManualSettlement

    return ManualSettlement.effective_for(payment)


class WebhookResponseSerializer(serializers.Serializer):
    """Every provider webhook answers `{"detail": ...}`, acknowledged or refused."""

    detail = serializers.CharField()
    code = serializers.CharField(required=False)


class CheckoutUrlSerializer(serializers.Serializer):
    checkout_url = serializers.URLField()


class ArchivedPaymentMakerspaceSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    slug = serializers.SlugField()
    name = serializers.CharField()


class ArchivedPaymentSummarySerializer(serializers.Serializer):
    makerspace = ArchivedPaymentMakerspaceSerializer()
    pending_count = serializers.IntegerField(min_value=0)
    total_count = serializers.IntegerField(min_value=1)


class StaffPaymentSerializer(MemberPaymentSerializer):
    # Amount and currency moved onto the member serializer, so staff inherit them. The
    # refund lines are NOT inherited: this serializer renders one embedded summary per
    # machine-service row, staff read refunds on the reconciliation list instead, and a
    # per-row refund query would grow the service queue's query count with its length.
    refunded_amount = None
    refunds = None
    refund_case = None
    refund_requestable = None
    offline_collection = None
    continue_in_app = None
    not_payable_reason = None
    still_owed = None
    # Machine-queue summaries do not render aging. Keep local-day lookups on the
    # ledger/history surfaces whose queries fetch the owning makerspace in bulk.
    due_state = None
    due_date = None

    def get_continue_in_app(self, payment) -> bool:
        return False

    class Meta(MemberPaymentSerializer.Meta):
        fields = tuple(
            name for name in MemberPaymentSerializer.Meta.fields
            if name not in {"refunded_amount", "refunds", "refund_case", "refund_requestable",
                            "due_at", "due_date", "due_state", "offline_collection", "method_label", "continue_in_app",
                            "not_payable_reason", "still_owed"}
        )
