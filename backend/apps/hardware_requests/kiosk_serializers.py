"""Bounded, discriminated kiosk online-command and work-package schemas (phase 9b).

Each command payload reuses the existing staff serializer for the same workflow, so
the kiosk cannot accept a field the staff route would refuse. Unknown kinds and
versions fail closed.
"""

from django.utils.translation import gettext
from drf_spectacular.utils import extend_schema_serializer
from rest_framework import serializers

from apps.boxes.serializers import QrResolveSerializer
from apps.evidence.models import EvidencePhoto
from apps.hardware_requests.direct_loan_serializers import (
    DirectLoanIssueSerializer,
    DirectLoanReturnSerializer,
)
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.hardware_requests.issue_block_reasons import ISSUE_BLOCK_REASONS
from apps.hardware_requests.kiosk_command_policy import OPERATIONS
from apps.inventory.kit_serializers import KitExpectationSerializer
from apps.hardware_requests.serializers import (
    AssignBoxSerializer,
    IssueRequestSerializer,
    ReturnRequestSerializer,
)
from apps.core.input_bounds import MaxItemsValidator


class _RequestRef(serializers.Serializer):
    request_id = serializers.IntegerField(min_value=1)


class _LoanRef(serializers.Serializer):
    loan_id = serializers.IntegerField(min_value=1)


class KioskAssignBoxSerializer(_RequestRef, AssignBoxSerializer):
    pass


class KioskReviewedIssueSerializer(_RequestRef, IssueRequestSerializer):
    pass


class KioskReviewedReturnSerializer(_RequestRef, ReturnRequestSerializer):
    pass


class KioskDirectReturnSerializer(_LoanRef, DirectLoanReturnSerializer):
    pass


PAYLOAD_SERIALIZERS = {
    "resolve_qr": QrResolveSerializer,
    "assign_box": KioskAssignBoxSerializer,
    "reviewed_issue": KioskReviewedIssueSerializer,
    "reviewed_return": KioskReviewedReturnSerializer,
    "direct_handout": DirectLoanIssueSerializer,
    "direct_return": KioskDirectReturnSerializer,
}
assert set(PAYLOAD_SERIALIZERS) == set(OPERATIONS)


class KioskOnlineCommandSerializer(serializers.Serializer):
    version = serializers.ChoiceField(choices=[1])
    kind = serializers.ChoiceField(choices=sorted(OPERATIONS))
    payload = serializers.DictField(child=serializers.JSONField(allow_null=True, validators=[MaxItemsValidator(50000)]), validators=[MaxItemsValidator(100)])

    def validate(self, attrs):
        inner = PAYLOAD_SERIALIZERS[attrs["kind"]](data=attrs["payload"])
        inner.is_valid(raise_exception=True)
        attrs["payload"] = inner.validated_data
        return attrs


class KioskOnlineCommandResultSerializer(serializers.Serializer):
    kind = serializers.CharField()
    result = serializers.DictField()


@extend_schema_serializer(component_name="KioskCommandError")  # or it inherits the name of ErrorSerializer
class KioskCommandErrorSerializer(ErrorSerializer):
    reason = serializers.CharField(
        required=False, help_text="What the workflow refused, e.g. qr_mismatch, qr_revoked or evidence_invalid.")


class KioskWorkPackageRequestSerializer(serializers.Serializer):
    # `direct_handout` is prospective: `id` is the borrower's user id, checked for an
    # active membership in the Station's makerspace before any display name returns.
    kind = serializers.ChoiceField(choices=["reviewed_request", "direct_loan", "direct_handout"])
    id = serializers.IntegerField(min_value=1)


class KioskWorkLineSerializer(serializers.Serializer):
    item_id = serializers.IntegerField(min_value=1, max_value=9223372036854775807)
    label = serializers.CharField()
    quantity = serializers.IntegerField()
    returned = serializers.IntegerField()
    requires_asset_qr = serializers.BooleanField(
        help_text="Each unit needs its own scanned label to be issued, and the line returns whole at the kiosk.")


class KioskKitExpectationSerializer(KitExpectationSerializer):
    per_unit = serializers.IntegerField(required=False)
    item_id = serializers.IntegerField(
        required=False, allow_null=True, help_text="Returns only: the line this part belongs to; null for the box.")


class KioskWorkPackageSerializer(serializers.Serializer):
    kind = serializers.CharField()
    id = serializers.IntegerField()
    status = serializers.CharField()
    display_label = serializers.CharField()
    person_display = serializers.CharField(allow_blank=True)
    box = serializers.CharField(allow_null=True)
    issue_blocked_reason = serializers.ChoiceField(
        choices=ISSUE_BLOCK_REASONS, allow_blank=True,
        help_text="Why this accepted request cannot be issued now, so that a kiosk does not record it offline; blank if it can.")
    lines = KioskWorkLineSerializer(many=True)
    kit_components = KioskKitExpectationSerializer(many=True)
    return_resolutions = serializers.ListField(child=serializers.CharField())
    expires_at = serializers.DateTimeField()
    command_age_limit_seconds = serializers.IntegerField()
    evidence_max_bytes = serializers.IntegerField()


class KioskEvidencePrepareSerializer(serializers.Serializer):
    """Declare size in bytes; PUT-only storage requires it (400 upload_size_required)."""
    size = serializers.IntegerField(required=False, min_value=1)
    evidence_type = serializers.ChoiceField(choices=EvidencePhoto.EvidenceType.choices)
    content_type = serializers.CharField(max_length=127)
    size_bytes = serializers.IntegerField(required=False, allow_null=True, min_value=0)

    def validate_content_type(self, value):
        from apps.maker_formats import normalise_declared_mime
        value = normalise_declared_mime(value)
        from django.conf import settings

        if value not in settings.EVIDENCE_ALLOWED_MIME:
            raise serializers.ValidationError(gettext("Unsupported evidence content type."))
        return value
