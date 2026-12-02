from django.utils.translation import gettext
from rest_framework import serializers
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
    item_id = serializers.IntegerField(min_value=1, max_value=9223372036854775807)
    broken = serializers.IntegerField(min_value=0, default=0)
    # "needs_fix" -> to-be-fixed shelf (default); "remove" -> scrapped out of inventory.
    disposition = serializers.ChoiceField(
        choices=["needs_fix", "remove"], default="needs_fix"
    )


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
    # Per-item units rejected as broken at handover (quantity-mode items only).
    rejects = IssueRejectSerializer(many=True, required=False, default=list, max_length=500)


class ReturnDueSerializer(serializers.Serializer):
    return_due_at = serializers.DateTimeField(allow_null=True)


class ReturnAssetResolutionSerializer(serializers.Serializer):
    asset_id = serializers.IntegerField(min_value=1, max_value=9223372036854775807)
    outcome = serializers.ChoiceField(choices=["returned", "damaged", "missing"])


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
    remark = serializers.CharField(allow_blank=False, trim_whitespace=True, max_length=2000)
    resolutions = ReturnItemResolutionSerializer(many=True, allow_empty=False, max_length=500)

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
