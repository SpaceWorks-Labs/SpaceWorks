from django.utils.translation import gettext
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.accounts.pii_presentation import mask_data, pii_visible
from apps.boxes.models import ScanCaptureSource
from apps.hardware_requests.self_checkout_serializers import PublicToolLoanSerializer
from apps.hardware_requests.serializers import ReturnItemResolutionSerializer
from apps.hardware_requests.staff_names import lending_person
from apps.hardware_requests.return_helpers import remaining_quantity
from apps.inventory.models import InventoryAsset, TrackingMode
from apps.inventory.kit_serializers import KitCountsField
from apps.makerspaces.waiver_state import active_waiver_for, current_acceptance


class DirectLoanItemSerializer(serializers.Serializer):
    product_id = serializers.IntegerField(min_value=1, max_value=9223372036854775807)
    quantity = serializers.IntegerField(min_value=1, max_value=2147483647)


class DirectLoanIssueSerializer(serializers.Serializer):
    kit_checklist = KitCountsField(required=False, default=list)
    borrower_id = serializers.IntegerField(min_value=1, max_value=9223372036854775807)
    evidence_id = serializers.IntegerField(min_value=1, max_value=9223372036854775807)
    remark = serializers.CharField(required=False, allow_blank=True, max_length=2000)
    container_id = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=9223372036854775807)
    qr_payloads = serializers.ListField(
        child=serializers.CharField(max_length=64),
        required=False,
        allow_empty=True,
        max_length=50,
    )
    items = DirectLoanItemSerializer(many=True, required=False, allow_empty=True, max_length=20)
    due_at = serializers.DateTimeField(
        required=False, allow_null=True,
        help_text="A due time staff chose; omitted or null uses the space's loan period. 400 `due_in_past` or "
                  "`due_too_late` (more than 365 days); 403 `guest_pass_on_site_only` after an on-site pass ends.")

    def validate(self, attrs):
        if (
            not attrs.get("qr_payloads")
            and not attrs.get("items")
            and attrs.get("container_id") is None
        ):
            raise serializers.ValidationError(
                gettext("Provide qr_payloads, items, or a container.")
            )
        return attrs


class DirectLoanReturnSerializer(serializers.Serializer):
    kit_checklist = KitCountsField(required=False, default=list)
    evidence_id = serializers.IntegerField(min_value=1, max_value=9223372036854775807)
    notes = serializers.CharField(max_length=2000)
    qr_payload = serializers.CharField(max_length=64, required=False, allow_blank=True)
    capture_source = serializers.ChoiceField(
        choices=[ScanCaptureSource.MANUAL, ScanCaptureSource.CAMERA], required=False, default="")
    allow_partial = serializers.BooleanField(required=False, default=False)
    # Decision 2434: the units the form showed as still out. Absent from an older client, which is not checked.
    seen_outstanding = serializers.IntegerField(min_value=0, required=False)
    # A container-only direct loan carries no request items to resolve.
    resolutions = ReturnItemResolutionSerializer(many=True, required=False, default=list, max_length=500)

    def validate(self, attrs):
        # Duplicate item_ids would each be applied by availability.return_items
        # (over-returning the item), and the full-resolution check only keeps the
        # last one. Reject them up front (mirrors ReturnRequestSerializer).
        item_ids = [resolution["item_id"] for resolution in attrs.get("resolutions") or []]
        if len(item_ids) != len(set(item_ids)):
            raise serializers.ValidationError(
                {"resolutions": gettext("Duplicate item_id values are not allowed.")}
            )
        return attrs


class DirectLoanUserAttributionSerializer(serializers.Serializer):
    username = serializers.CharField()
    role = serializers.CharField()


class DirectLoanReturnAssetSerializer(serializers.Serializer):
    asset_id = serializers.IntegerField()
    asset_tag = serializers.CharField()


class DirectLoanReturnItemSerializer(serializers.Serializer):
    item_id = serializers.IntegerField(min_value=1, max_value=9223372036854775807)
    product_name = serializers.CharField()
    remaining_quantity = serializers.IntegerField()
    tracking_mode = serializers.CharField()
    assets = DirectLoanReturnAssetSerializer(many=True)


def _issued_assets(makerspace_ids, asset_ids):
    return InventoryAsset.objects.filter(
        pk__in=asset_ids, makerspace_id__in=makerspace_ids, status=InventoryAsset.Status.ISSUED,
    ).only("id", "asset_tag", "product_id", "makerspace_id").order_by("pk")


def _asset_ids(loan):
    return {int(asset_id) for asset_id in (loan.asset_ids or [])}


class DirectLoanListSerializer(serializers.ListSerializer):
    def to_representation(self, data):
        loans = list(data)
        asset_ids = {asset_id for loan in loans for asset_id in _asset_ids(loan)}
        self.issued_assets = {
            (asset.makerspace_id, asset.pk): asset
            for asset in _issued_assets({loan.makerspace_id for loan in loans}, asset_ids)
        }
        return super().to_representation(loans)


class DirectLoanSerializer(PublicToolLoanSerializer):
    class Meta:
        list_serializer_class = DirectLoanListSerializer

    id = serializers.IntegerField(read_only=True)
    # Lane L15: the loan's request, which every loan-charge route is addressed by.
    request_id = serializers.IntegerField(read_only=True)
    target_type = serializers.CharField(read_only=True)
    target_label = serializers.CharField(read_only=True)
    container_id = serializers.IntegerField(read_only=True)
    container_label = serializers.SerializerMethodField()
    due_at = serializers.DateTimeField(read_only=True, allow_null=True)
    issue_evidence_id = serializers.IntegerField(
        source="request.issue_evidence_id",
        read_only=True,
        allow_null=True,
    )
    return_evidence_id = serializers.IntegerField(read_only=True, allow_null=True)
    return_notes = serializers.CharField(read_only=True, allow_blank=True)
    return_scan_required = serializers.SerializerMethodField()
    source = serializers.CharField(read_only=True)
    issued_by = serializers.SerializerMethodField()
    return_items = serializers.SerializerMethodField()

    @extend_schema_field(serializers.BooleanField())
    def get_return_scan_required(self, obj) -> bool:
        return bool(obj.qr_ids or obj.qr_code_id or obj.container_id)

    @extend_schema_field(DirectLoanReturnItemSerializer(many=True))
    def get_return_items(self, obj) -> list[dict[str, object]]:
        # Per-item info the return modal needs to build resolutions: the request
        # item id, outstanding quantity, tracking mode, and (for individual-tracked
        # items) the still-issued physical units pulled from the loan's asset_ids.
        if "items" in getattr(obj.request, "_prefetched_objects_cache", {}):
            items = sorted(obj.request.items.all(), key=lambda item: item.product.name)
        else:
            items = list(
                obj.request.items.select_related("product").order_by("product__name")
            )
        asset_ids = _asset_ids(obj)
        cached = getattr(self.parent, "issued_assets", None)
        if cached is None:
            assets = _issued_assets([obj.makerspace_id], asset_ids)
        else:
            assets = [cached[(obj.makerspace_id, pk)] for pk in sorted(asset_ids) if (obj.makerspace_id, pk) in cached]
        assets_by_product: dict[int, list[dict[str, object]]] = {}
        for asset in assets:
            assets_by_product.setdefault(asset.product_id, []).append(
                {"asset_id": asset.id, "asset_tag": asset.asset_tag}
            )
        result = []
        for item in items:
            remaining = remaining_quantity(item)
            if remaining <= 0:
                continue
            is_individual = item.product.tracking_mode == TrackingMode.INDIVIDUAL
            result.append(
                {
                    "item_id": item.id,
                    "product_name": item.product.name,
                    "remaining_quantity": remaining,
                    "tracking_mode": item.product.tracking_mode,
                    "assets": assets_by_product.get(item.product_id, []) if is_individual else [],
                }
            )
        return result

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_container_label(self, obj):
        return obj.container.label if obj.container else None

    @extend_schema_field(DirectLoanUserAttributionSerializer(allow_null=True))
    def get_issued_by(self, obj):
        return lending_person(self.context, obj.makerspace_id, getattr(obj.request, "issued_by", None))


class DirectLoanMemberSerializer(serializers.Serializer):
    membership_id = serializers.IntegerField(source="id", read_only=True, allow_null=True,
                                             help_text="Null for a guest-pass holder, who has no membership.")
    user_id = serializers.IntegerField(source="user.id", read_only=True)
    display_name = serializers.CharField(source="user.display_name", read_only=True)
    username = serializers.CharField(source="user.username", read_only=True)
    is_walk_in = serializers.BooleanField(source="user.is_walk_in", read_only=True)
    is_guest_pass = serializers.SerializerMethodField()
    pass_valid_until = serializers.SerializerMethodField()
    waiver_current = serializers.SerializerMethodField(
        help_text="Whether the member's acceptance of the active waiver is on file, signed or witnessed.")

    def to_representation(self, instance):
        data = super().to_representation(instance)
        view = self.context.get("view")
        if view is not None and not pii_visible(view.request.user, view.kwargs["makerspace_id"], subject=instance.user):
            mask_data(data, ("display_name",))
        return data

    def get_is_guest_pass(self, obj) -> bool:
        return bool(getattr(obj, "is_guest_pass", False))

    def get_waiver_current(self, obj) -> bool:
        # screens-01a F12: the desk is not asked to witness a waiver that is already recorded.
        if getattr(obj, "id", None) is None:
            return False
        waivers = self.__dict__.setdefault("_active_waivers", {})  # one lookup per listing, not per row
        if obj.makerspace_id not in waivers:
            waivers[obj.makerspace_id] = active_waiver_for(obj.makerspace_id)
        return current_acceptance(obj, active_waiver=waivers[obj.makerspace_id])

    @extend_schema_field({"type": "string", "format": "date-time", "nullable": True})
    def get_pass_valid_until(self, obj):
        value = getattr(obj, "pass_valid_until", None)
        return value.isoformat() if value else None
