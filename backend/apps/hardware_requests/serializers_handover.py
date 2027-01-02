from django.utils.translation import gettext
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers
from apps.boxes.models import ScanCaptureSource
from apps.inventory.kit_serializers import KitCountsField


class AcceptQuantitySerializer(serializers.Serializer):
    item_id = serializers.IntegerField(min_value=1, max_value=9223372036854775807)
    quantity = serializers.IntegerField(min_value=0)


class AcceptRequestSerializer(serializers.Serializer):
    accepted_quantities = serializers.ListField(
        child=AcceptQuantitySerializer(),
        required=False, max_length=500,
    )

    def validate(self, attrs):
        item_ids = [entry["item_id"] for entry in attrs.get("accepted_quantities", [])]
        if len(item_ids) != len(set(item_ids)):
            raise serializers.ValidationError(
                {"accepted_quantities": gettext("Duplicate item_id values are not allowed.")}
            )
        return attrs


class RejectRequestSerializer(serializers.Serializer):
    reason = serializers.CharField(allow_blank=False, trim_whitespace=True, max_length=2000)


class AssignBoxSerializer(serializers.Serializer):
    box_code = serializers.CharField(max_length=32)


class IssueRejectSerializer(serializers.Serializer):
    item_id = serializers.IntegerField(min_value=1, max_value=9223372036854775807, required=False)
    asset_qr_payload = serializers.CharField(max_length=2048, required=False)
    broken = serializers.IntegerField(min_value=0, default=0)
    disposition = serializers.ChoiceField(
        choices=["needs_fix", "remove", "damaged"], default="needs_fix"
    )

    def validate(self, attrs):
        if attrs.get("asset_qr_payload"):
            if attrs["broken"] not in (0, 1) or attrs["disposition"] == "remove":
                raise serializers.ValidationError(gettext("Reject one scanned unit to maintenance or damaged stock."))
        elif "item_id" not in attrs or attrs["disposition"] == "damaged":
            raise serializers.ValidationError(gettext("A counted reject needs a request line and a counted disposition."))
        return attrs


@extend_schema_field({"type": "object", "additionalProperties": {"type": "integer", "minimum": 0, "maximum": 2147483647}})
class IssueQuantitiesField(serializers.DictField):
    child = serializers.IntegerField(min_value=-2147483648, max_value=2147483647)

    def to_internal_value(self, data):
        quantities = super().to_internal_value(data)
        result = {}
        for key, value in quantities.items():
            if len(key) > 19 or not key.isascii() or not key.isdecimal():
                raise serializers.ValidationError(gettext("Issue quantity keys must be request line IDs."))
            item_id = int(key)
            if not 1 <= item_id <= 9223372036854775807 or item_id in result:
                raise serializers.ValidationError(gettext("Issue quantity keys must be unique request line IDs."))
            result[item_id] = value
        if len(result) > 500:
            raise serializers.ValidationError(gettext("Provide at most 500 issue quantities."))
        return result


class IssueRequestSerializer(serializers.Serializer):
    kit_checklist = KitCountsField(required=False, default=list)
    evidence_id = serializers.IntegerField(min_value=1, max_value=9223372036854775807)
    remark = serializers.CharField(
        required=False,
        allow_blank=True,
        default="", max_length=2000,
    )
    asset_qr_payloads = serializers.ListField(
        child=serializers.CharField(max_length=2048),
        required=False,
        default=list, max_length=2000,
    )
    issue_quantities = IssueQuantitiesField(required=False, help_text="Map of request line IDs to actual issued quantities. Omitted lines issue all accepted sound units.")
    short_reason = serializers.CharField(required=False, allow_blank=True, max_length=500)
    expected_box_id = serializers.IntegerField(min_value=1, max_value=9223372036854775807, required=False)
    rejects = IssueRejectSerializer(many=True, required=False, default=list, max_length=500)


class ReturnDueSerializer(serializers.Serializer):
    return_due_at = serializers.DateTimeField(allow_null=True)


class ReturnAssetResolutionSerializer(serializers.Serializer):
    asset_id = serializers.IntegerField(min_value=1, max_value=9223372036854775807)
    outcome = serializers.ChoiceField(choices=["returned", "damaged", "missing"])
    qr_payload = serializers.CharField(max_length=64, required=False, allow_blank=True)
    capture_source = serializers.ChoiceField(choices=ScanCaptureSource.choices, required=False)


class ReturnItemResolutionSerializer(serializers.Serializer):
    item_id = serializers.IntegerField(min_value=1, max_value=9223372036854775807)
    returned = serializers.IntegerField(min_value=0, default=0)
    damaged = serializers.IntegerField(min_value=0, default=0)
    missing = serializers.IntegerField(min_value=0, default=0)
    assets = ReturnAssetResolutionSerializer(many=True, required=False, default=list, max_length=500)


class ReturnRequestSerializer(serializers.Serializer):
    kit_checklist = KitCountsField(required=False, default=list)
    evidence_id = serializers.IntegerField(min_value=1, max_value=9223372036854775807)
    box_code = serializers.CharField(max_length=32)
    capture_source = serializers.ChoiceField(choices=ScanCaptureSource.choices, required=False, default="")
    remark = serializers.CharField(allow_blank=False, trim_whitespace=True, max_length=2000)
    resolutions = ReturnItemResolutionSerializer(many=True, allow_empty=False, max_length=500)
    # Decision 2434: the units the form showed as still out. Absent from an older client, which is not checked.
    seen_outstanding = serializers.IntegerField(min_value=0, required=False)

    def validate(self, attrs):
        item_ids = [resolution["item_id"] for resolution in attrs["resolutions"]]
        if len(item_ids) != len(set(item_ids)):
            raise serializers.ValidationError(
                {"resolutions": gettext("Duplicate item_id values are not allowed.")}
            )
        asset_ids = []
        for resolution in attrs["resolutions"]:
            asset_ids.extend(asset["asset_id"] for asset in resolution.get("assets", []))
            if (
                resolution["returned"]
                + resolution["damaged"]
                + resolution["missing"]
                + len(resolution.get("assets", []))
            ) == 0:
                raise serializers.ValidationError(
                    {"resolutions": gettext("Each resolution must resolve at least one item.")}
                )
        if len(asset_ids) != len(set(asset_ids)):
            raise serializers.ValidationError(
                {"resolutions": gettext("Duplicate asset_id values are not allowed.")}
            )
        return attrs
