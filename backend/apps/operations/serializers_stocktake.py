from django.utils.translation import gettext
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers
from apps.inventory.availability_types import MAX_STOCK_QUANTITY
from apps.operations.models import StocktakeLine, StocktakeSession
from apps.operations.services_stocktake_helpers import _lines_not_applied


class StocktakeCreateSerializer(serializers.Serializer):
    blind = serializers.BooleanField(required=False)
    container_id = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=9223372036854775807)
    notes = serializers.CharField(required=False, allow_blank=True, max_length=2000)


class StocktakeLineInputSerializer(serializers.Serializer):
    product_id = serializers.IntegerField(required=False, min_value=1, max_value=9223372036854775807)
    asset_id = serializers.IntegerField(required=False, min_value=1, max_value=9223372036854775807)
    container_id = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=9223372036854775807)
    counted_quantity = serializers.IntegerField(min_value=0, max_value=MAX_STOCK_QUANTITY)
    condition = serializers.ChoiceField(choices=StocktakeLine.Condition.choices, default=StocktakeLine.Condition.AVAILABLE)
    notes = serializers.CharField(required=False, allow_blank=True, max_length=2000)
    scanned = serializers.BooleanField(
        default=False,
        help_text="True when the unit's own QR label was scanned for this line. A scanned unit cannot be counted as missing or lost.",
    )

    def validate(self, attrs):
        if bool(attrs.get("product_id")) == bool(attrs.get("asset_id")):
            raise serializers.ValidationError(gettext("Provide exactly one of product_id or asset_id."))
        return attrs


class StocktakeScanInputSerializer(serializers.Serializer):
    payload = serializers.CharField(max_length=64)


class StocktakeScanResultSerializer(serializers.Serializer):
    type = serializers.ChoiceField(choices=["box", "asset", "product"])
    container_id = serializers.IntegerField(required=False)
    asset_id = serializers.IntegerField(required=False)
    product_id = serializers.IntegerField(required=False)
    label = serializers.CharField(required=False)
    code = serializers.CharField(required=False)
    asset_tag = serializers.CharField(required=False)
    product = serializers.CharField(required=False)
    name = serializers.CharField(required=False)
    status = serializers.CharField(required=False)


class StocktakeLineSerializer(serializers.ModelSerializer):
    expected_quantity = serializers.IntegerField(read_only=True, allow_null=True)
    variance_quantity = serializers.IntegerField(read_only=True, allow_null=True)

    def to_representation(self, instance):
        result = super().to_representation(instance)
        if instance.stocktake.blind and instance.stocktake.status in ('draft', 'counting'):
            result['expected_quantity'] = None
            result['variance_quantity'] = None
            if instance.asset_id and instance.counted_quantity == 0:
                # A missing unit's line keeps the status in the records, which a blind count may not tell.
                result['condition'] = StocktakeLine.Condition.UNKNOWN
        return result

    class Meta:
        model = StocktakeLine
        fields = [
            "id",
            "product",
            "asset",
            "container",
            "expected_quantity",
            "counted_quantity",
            "variance_quantity",
            "condition",
            "notes",
        ]


class StocktakeSerializer(serializers.ModelSerializer):
    approval_required = serializers.BooleanField(read_only=True)
    lines = StocktakeLineSerializer(many=True, read_only=True)

    class Meta:
        model = StocktakeSession
        fields = [
            "id",
            "makerspace",
            "container",
            "status",
            "started_by",
            "approved_by",
            "started_at",
            "completed_at",
            "approved_at",
            "notes",
            "blind",
            "variance_threshold",
            "approval_required",
            "lines",
        ]


class StocktakeDetailSerializer(StocktakeSerializer):
    not_applied_lines = serializers.SerializerMethodField(
        help_text="Ids of the lines that changed no stock although they should have, once the count is applied. Count these again.")

    @extend_schema_field(serializers.ListField(child=serializers.IntegerField()))
    def get_not_applied_lines(self, stocktake):
        if stocktake.status != StocktakeSession.Status.APPLIED:
            return []
        return _lines_not_applied(
            stocktake.lines.all(), set(stocktake.ledger_entries.values_list("line_id", flat=True)))

    class Meta(StocktakeSerializer.Meta):
        fields = [*StocktakeSerializer.Meta.fields, "not_applied_lines"]


class StocktakeSkippedLineSerializer(serializers.Serializer):
    line_id = serializers.IntegerField()
    code = serializers.CharField()
    reason = serializers.CharField()


class StocktakeApplySerializer(StocktakeSerializer):
    skipped_lines = StocktakeSkippedLineSerializer(many=True, read_only=True)

    class Meta(StocktakeSerializer.Meta):
        fields = [*StocktakeSerializer.Meta.fields, "skipped_lines"]
