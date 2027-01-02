from django.utils.translation import gettext
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers
from apps.accounts import rbac
from apps.inventory.availability_types import MAX_STOCK_QUANTITY
from apps.makerspaces.colleague_names import Colleagues
from apps.operations.models import StocktakeLine, StocktakeSession
from apps.operations.services_stocktake_helpers import _lines_not_applied
from apps.operations.services_stocktake_recounted import lines_counted_again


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

    def to_representation(self, stocktake):
        """The account id of a colleague of another unit is left out, as in the requests list (decision 2344)."""
        data, request = super().to_representation(stocktake), self.context.get("request")
        if request is not None:
            known = self.context.setdefault("_colleagues", {})
            space_id = stocktake.makerspace_id
            if space_id not in known:
                known[space_id] = Colleagues(
                    request.user, space_id, (rbac.Action.EDIT_INVENTORY, rbac.Action.VIEW_INVENTORY))
            for person in ("started_by", "approved_by"):
                if not known[space_id].knows_staff(getattr(stocktake, f"{person}_id")):
                    data[person] = None
        return data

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


class StocktakeCountedAgainSerializer(serializers.Serializer):
    line_id = serializers.IntegerField()
    counted_at = serializers.DateTimeField()


class StocktakeDetailSerializer(StocktakeSerializer):
    not_applied_lines = serializers.SerializerMethodField(
        help_text="Ids of the lines that changed no stock although they should have, once the count is applied. "
                  "Count these again, unless `counted_again` names them.")
    counted_again = serializers.SerializerMethodField(
        help_text="The lines of `not_applied_lines` whose item a newer applied count settled, with the time of that count.")

    @extend_schema_field(serializers.ListField(child=serializers.IntegerField()))
    def get_not_applied_lines(self, stocktake):
        if stocktake.status != StocktakeSession.Status.APPLIED:
            return []
        return _lines_not_applied(
            stocktake.lines.all(), set(stocktake.ledger_entries.values_list("line_id", flat=True)))

    @extend_schema_field(StocktakeCountedAgainSerializer(many=True))
    def get_counted_again(self, stocktake):
        rows = lines_counted_again(stocktake, self.get_not_applied_lines(stocktake))
        return StocktakeCountedAgainSerializer(rows, many=True).data

    class Meta(StocktakeSerializer.Meta):
        fields = [*StocktakeSerializer.Meta.fields, "not_applied_lines", "counted_again"]


class StocktakeSkippedLineSerializer(serializers.Serializer):
    line_id = serializers.IntegerField()
    code = serializers.CharField()
    reason = serializers.CharField()


class StocktakeApplySerializer(StocktakeSerializer):
    skipped_lines = StocktakeSkippedLineSerializer(many=True, read_only=True)

    class Meta(StocktakeSerializer.Meta):
        fields = [*StocktakeSerializer.Meta.fields, "skipped_lines"]
