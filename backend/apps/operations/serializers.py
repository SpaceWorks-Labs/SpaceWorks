from django.utils.translation import gettext
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.operations.serializers_health import (
    ContainerAssetSummarySerializer,
    ContainerProductSummarySerializer,
    EmptySerializer,
    GenericObjectSerializer,
    HealthSerializer,
    ReadinessSerializer,
)

from apps.boxes.models import Box, QrCode
from apps.boxes.serializers import BoxSerializer, QrCodeSerializer
from apps.inventory.availability_types import MAX_STOCK_QUANTITY
from apps.inventory.models import InventoryAsset, InventoryProduct
from apps.inventory.kit_serializers import KitDefinitionField
from apps.operations.models import (
    QrPrintBatch,
    QrPrintBatchItem,
    StockTransfer,
    StockTransferLine,
    StocktakeLine,
    StocktakeSession,
)


class ContainerContentsSerializer(serializers.Serializer):
    container = BoxSerializer()
    products = ContainerProductSummarySerializer(many=True)
    assets = ContainerAssetSummarySerializer(many=True)
    children = BoxSerializer(many=True)


class ContainerScanHistoryItemSerializer(serializers.Serializer):
    id = serializers.CharField()
    source = serializers.CharField()
    context = serializers.CharField()
    actor = serializers.IntegerField(allow_null=True)
    created_at = serializers.DateTimeField()


class ContainerHistorySerializer(serializers.Serializer):
    container = serializers.IntegerField()
    scans = ContainerScanHistoryItemSerializer(many=True)


class AnalyticsSummarySerializer(serializers.Serializer):
    products = serializers.IntegerField()
    assets = serializers.IntegerField()
    active_loans = serializers.IntegerField()
    available_quantity = serializers.IntegerField()
    issued_quantity = serializers.IntegerField()
    damaged_quantity = serializers.IntegerField()
    missing_quantity = serializers.IntegerField()
    asset_available = serializers.IntegerField()
    asset_reserved = serializers.IntegerField()
    asset_issued = serializers.IntegerField()
    asset_damaged = serializers.IntegerField()
    asset_lost = serializers.IntegerField()
    asset_maintenance = serializers.IntegerField()
    asset_retired = serializers.IntegerField()


class LedgerUnitSerializer(serializers.Serializer):
    asset_tag = serializers.CharField()
    serial_number = serializers.CharField(allow_blank=True)


class LedgerRowSerializer(serializers.Serializer):
    source = serializers.ChoiceField(choices=["request", "self_checkout", "direct_handout"])
    item_name = serializers.CharField()
    container = serializers.CharField(allow_null=True, allow_blank=True, required=False)
    holder = serializers.CharField(allow_blank=True)
    quantity = serializers.IntegerField()
    units = LedgerUnitSerializer(many=True)
    target_label = serializers.CharField(
        allow_blank=True,
        allow_null=True,
        required=False,
    )
    since = serializers.DateTimeField(allow_null=True)
    due = serializers.DateTimeField(allow_null=True)
    makerspace_id = serializers.IntegerField()
    timezone = serializers.CharField(required=False, allow_blank=True, help_text="The row's space zone: its due day.")
    reference_id = serializers.IntegerField()
    status = serializers.CharField()
    request_id = serializers.IntegerField(allow_null=True, required=False)
    product_id = serializers.IntegerField(allow_null=True, required=False)
    holder_id = serializers.IntegerField(allow_null=True, required=False)


class LedgerResponseSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.CharField(allow_null=True, required=False)
    previous = serializers.CharField(allow_null=True, required=False)
    results = LedgerRowSerializer(many=True)


class AssetGenerateItemSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    asset_tag = serializers.CharField()
    qr = QrCodeSerializer()


class AssetGenerateResultSerializer(serializers.Serializer):
    assets = AssetGenerateItemSerializer(many=True, max_length=1000)
    print_batch_id = serializers.IntegerField(allow_null=True, min_value=1, max_value=9223372036854775807)


class QrPrintBatchItemResultSerializer(serializers.Serializer):
    id = serializers.IntegerField()


class StockTransferLineInputSerializer(serializers.Serializer):
    product_id = serializers.IntegerField(required=False, min_value=1, max_value=9223372036854775807)
    asset_id = serializers.IntegerField(required=False, min_value=1, max_value=9223372036854775807)
    quantity = serializers.IntegerField(min_value=1, max_value=MAX_STOCK_QUANTITY, default=1)
    from_status = serializers.ChoiceField(choices=InventoryAsset.Status.choices, required=False, allow_blank=True)
    to_status = serializers.ChoiceField(choices=InventoryAsset.Status.choices, required=False, allow_blank=True)
    notes = serializers.CharField(required=False, allow_blank=True, max_length=2000)

    def validate(self, attrs):
        if bool(attrs.get("product_id")) == bool(attrs.get("asset_id")):
            raise serializers.ValidationError(gettext("Provide exactly one of product_id or asset_id."))
        if attrs.get("asset_id") and attrs.get("quantity", 1) != 1:
            raise serializers.ValidationError(
                {"quantity": gettext("Transfer quantity is out of range.")}, code="quantity_out_of_range")
        return attrs


class StockTransferCreateSerializer(serializers.Serializer):
    idempotency_key = serializers.RegexField(
        r"\A[\x21-\x7e]+\Z", required=False, max_length=128, trim_whitespace=False,
        help_text="A client-generated key scoped to the caller and source makerspace. Reuse for an identical retry.",
    )
    source_container_id = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=9223372036854775807)
    destination_container_id = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=9223372036854775807)
    destination_makerspace_id = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=9223372036854775807)
    reason = serializers.CharField(allow_blank=False, max_length=2000)
    lines = StockTransferLineInputSerializer(many=True, allow_empty=False, max_length=500)


class StockTransferLineSerializer(serializers.ModelSerializer):
    class Meta:
        model = StockTransferLine
        fields = ["id", "product", "asset", "quantity", "from_status", "to_status", "notes"]


class StockTransferSerializer(serializers.ModelSerializer):
    lines = StockTransferLineSerializer(many=True, read_only=True)

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["lines"].sort(key=lambda line: line["id"])
        return data

    class Meta:
        model = StockTransfer
        fields = [
            "id",
            "makerspace",
            "source_container",
            "destination_container",
            "source_makerspace",
            "destination_makerspace",
            "created_by",
            "reason",
            "status",
            "created_at",
            "applied_at",
            "lines",
        ]


from .serializers_stocktake import (
    StocktakeCreateSerializer,
    StocktakeLineInputSerializer,
    StocktakeScanInputSerializer,
    StocktakeScanResultSerializer,
    StocktakeLineSerializer,
    StocktakeSerializer,
)


class ContainerMoveSerializer(serializers.Serializer):
    expected_updated_at = serializers.DateTimeField(
        required=False, help_text="The updated_at value from when the edit form opened.",
    )
    kit_components = KitDefinitionField(required=False)
    parent_id = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=9223372036854775807)
    label = serializers.CharField(required=False, max_length=200)
    location = serializers.CharField(required=False, allow_blank=True, max_length=200)
    description = serializers.CharField(required=False, allow_blank=True, max_length=10000)
    is_active = serializers.BooleanField(required=False)


class AssetGenerateSerializer(serializers.Serializer):
    count = serializers.IntegerField(min_value=1, max_value=200)
    add_units = serializers.BooleanField(default=False, help_text="Create exactly count new units and label them.")
    name_prefix = serializers.CharField(required=False, allow_blank=True, max_length=100)
    serial_numbers = serializers.ListField(child=serializers.CharField(max_length=100), required=False, max_length=200)
    print_batch_id = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=9223372036854775807)
    create_print_batch = serializers.BooleanField(default=False)


class QrPrintBatchSerializer(serializers.ModelSerializer):
    class Meta:
        model = QrPrintBatch
        fields = ["id", "makerspace", "title", "status", "created_by", "created_at", "printed_at"]


class QrPrintBatchItemSerializer(serializers.ModelSerializer):
    qr_code = serializers.SerializerMethodField(
        help_text="Null once the code was revoked: the label is not printed. Add the target's new code to replace it.")

    @extend_schema_field(QrCodeSerializer(allow_null=True))
    def get_qr_code(self, item):
        if item.qr_code.status != QrCode.Status.ACTIVE:
            return None
        return QrCodeSerializer(item.qr_code, context=self.context).data

    class Meta:
        model = QrPrintBatchItem
        fields = ["id", "qr_code", "label_text", "target_type", "target_id", "sort_order"]


class QrPrintBatchDetailSerializer(QrPrintBatchSerializer):
    items = QrPrintBatchItemSerializer(many=True, read_only=True)

    class Meta(QrPrintBatchSerializer.Meta):
        fields = QrPrintBatchSerializer.Meta.fields + ["items"]


class QrPrintBatchCreateSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=200)


class QrPrintBatchItemCreateSerializer(serializers.Serializer):
    qr_code_id = serializers.IntegerField(min_value=1, max_value=9223372036854775807)
    label_text = serializers.CharField(required=False, allow_blank=True, max_length=255)
    sort_order = serializers.IntegerField(min_value=0, max_value=2147483647, required=False)
