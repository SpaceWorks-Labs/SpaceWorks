"""The money facts a staff job row shows: whether a reprint is covered, and whether it was refunded."""

from rest_framework import serializers

from apps.machines.job_money_gate import refunded
from apps.machines.service_reprint_money import covers_rerun


class JobMoneyFields(serializers.Serializer):
    reprint_covered = serializers.SerializerMethodField(
        help_text="On a failed job: whether a reprint is paid by the original's charge (decision 2232).")
    payment_refunded = serializers.SerializerMethodField(
        help_text="A prepaid job whose charge was refunded: it cannot queue or run unless staff run it free.")

    def get_reprint_covered(self, obj) -> bool:
        # Only a failed prepaid job can be covered; every other row answers without a query.
        return obj.status == "failed" and obj.prepay and covers_rerun(obj)

    def get_payment_refunded(self, obj) -> bool:
        return obj.status in ("pending", "changes_requested", "quoted", "accepted") and refunded(obj)
