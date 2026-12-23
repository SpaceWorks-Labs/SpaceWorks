"""Line-web-02-r2 F13 (decisions 2092, P6-F8): the reason codes the finance screens offer, per command.

Staff used to type a machine code (`^[a-z][a-z0-9_]{0,63}$`) and the button stayed disabled with no word why. The
detail payloads now carry these lists, and the screens offer them as a choice. The command serializers keep
accepting any code of that shape (older clients, and codes already frozen in decisions and audit rows), so this
list is what the screens OFFER, not what the server refuses. The web translates each code's label.
"""
from rest_framework import serializers

REASON_CODES = {
    "cancel": ("claim_withdrawn", "duplicate_obligation", "decision_reversed", "budget_closed", "not_payable"),
    "hold": ("evidence_missing", "eligibility_review", "dispute_open", "legal_retention", "audit_request"),
    "release_hold": ("evidence_received", "review_complete", "dispute_resolved", "retention_ended", "placed_in_error"),
    "acknowledge_eligibility": ("evidence_reviewed", "attendance_corrected", "project_corrected"),
    "verify_payee": ("routing_confirmed", "owner_confirmed"),
    "request_payee_correction": ("routing_mismatch", "name_mismatch", "unsupported_method", "incomplete_details"),
    "record": ("paid_by_other_method", "paid_by_third_party"),
    "amend": ("amount_typo", "reference_typo", "date_typo", "method_typo", "duplicate_record", "recorded_in_error"),
    "reveal_payee": ("routing_review", "payment_in_progress", "owner_request", "audit_check"),
}


def reason_codes():
    return {command: list(codes) for command, codes in REASON_CODES.items()}


class ReasonCodesSerializer(serializers.Serializer):
    cancel = serializers.ListField(child=serializers.CharField(), help_text="Cancel or close-remainder reasons.")
    hold = serializers.ListField(child=serializers.CharField())
    release_hold = serializers.ListField(child=serializers.CharField())
    acknowledge_eligibility = serializers.ListField(child=serializers.CharField())
    verify_payee = serializers.ListField(child=serializers.CharField())
    request_payee_correction = serializers.ListField(child=serializers.CharField())
    record = serializers.ListField(child=serializers.CharField(), help_text="Needed when the method is `other`.")
    amend = serializers.ListField(child=serializers.CharField())
    reveal_payee = serializers.ListField(child=serializers.CharField())
