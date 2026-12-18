from django.utils.translation import gettext
from django.db import transaction
from django.utils.text import slugify  # noqa: F401  (kept in place so file:line pins do not shift)
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers
from apps.accounts import rbac

from apps.inventory import public_image_storage
from apps.inventory.availability_types import MAX_STOCK_QUANTITY
from apps.inventory.models import (
    Category,
    InventoryAsset,
    InventoryProduct,
    PublicAvailabilityMode,
    TrackingMode,
)
from apps.makerspaces import limits
from apps.makerspaces.models import Makerspace
from apps.inventory.kit_serializers import KitDefinitionField
from apps.makerspaces.guards import SurfaceOff, require_feature, require_module_locked

QUANTITY_BUCKET_FIELDS = (
    "total_quantity",
    "available_quantity",
    "reserved_quantity",
    "issued_quantity",
    "damaged_quantity",
    "lost_quantity",
)
CREATE_PROTECTED_BUCKET_FIELDS = (
    "reserved_quantity",
    "issued_quantity",
    "damaged_quantity",
    "lost_quantity",
)


class InventoryProductAdminSerializer(serializers.ModelSerializer):
    kit_components = KitDefinitionField(required=False)
    category = serializers.PrimaryKeyRelatedField(
        queryset=Category.objects.all(),
        allow_null=True,
        required=False,
    )
    image_url = serializers.SerializerMethodField()

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        request = self.context.get("request")
        if request:
            for name in ("box", "category"):
                field = self.fields[name]
                field.queryset = rbac.scope_by_action(request.user, rbac.Action.EDIT_INVENTORY,
                                                     field.queryset)

    class Meta:
        model = InventoryProduct
        fields = [
            "id",
            "makerspace",
            "box",
            "category",
            "name",
            "manufacturer", "model", "sku", "barcode", "supplier",
            "reorder_point", "reorder_quantity", "is_consumable", "public_show_expected_back", "event_only", "kit_components",
            "description",
            "unit_cost", "cost_currency", "cost_unit",
            "borrowing_terms",
            "image_key",
            "image_url",
            "tracking_mode",
            "loan_days",
            "max_renewals",
            "total_quantity",
            "available_quantity",
            "reserved_quantity",
            "issued_quantity",
            "damaged_quantity",
            "lost_quantity",
            "needs_fix_quantity",
            "is_public",
            "public_self_checkout_enabled",
            "show_public_count",
            "public_availability_mode",
            "storage_location",
            "is_archived",
            "created_at",
            "updated_at",
        ]
        # makerspace is read-only: it is set from the URL scope on create and must
        # never be reassigned on PATCH, or a manager in one tenant could move a
        # product into another. Box scope is enforced in the view (it knows the
        # authoritative makerspace).
        # needs_fix_quantity is owned by the handover/shelf workflow (never set directly).
        read_only_fields = [
            "id",
            "makerspace",
            "image_key",
            "image_url",
            "needs_fix_quantity",
            "created_at",
            "updated_at",
        ]
        extra_kwargs = {"description": {"max_length": 10000}}  # TextField column has no length of its own

    @extend_schema_field({"type": "string", "format": "uri", "nullable": True})
    def get_image_url(self, obj):
        return public_image_storage.public_url(obj.image_key) or None

    def validate_price(self, attrs):
        from apps.inventory.cost_basis import validate_price
        values = {name: attrs.get(name, getattr(self.instance, name, default))
                  for name, default in (("unit_cost", None), ("cost_currency", ""), ("cost_unit", ""))}
        validate_price(values["unit_cost"], values["cost_currency"], values["cost_unit"], "count")
        consumable = attrs.get("is_consumable", getattr(self.instance, "is_consumable", False))
        mode = attrs.get("tracking_mode", getattr(self.instance, "tracking_mode", TrackingMode.QUANTITY))
        if consumable and mode != TrackingMode.QUANTITY:
            raise serializers.ValidationError({"is_consumable": gettext("Only quantity-tracked items can be consumables.")})

    def validate_tracking_mode(self, value):
        if value not in TrackingMode.values:
            raise serializers.ValidationError(gettext("Invalid tracking mode."))
        return value

    def validate_public_availability_mode(self, value):
        if value not in PublicAvailabilityMode.values:
            raise serializers.ValidationError(gettext("Invalid public availability mode."))
        return value


class InventoryProductAdminCreateSerializer(InventoryProductAdminSerializer):
    total_quantity = serializers.IntegerField(required=False, min_value=0, max_value=MAX_STOCK_QUANTITY)
    available_quantity = serializers.IntegerField(required=False, min_value=0, max_value=MAX_STOCK_QUANTITY)

    class Meta(InventoryProductAdminSerializer.Meta):
        read_only_fields = [
            *InventoryProductAdminSerializer.Meta.read_only_fields,
            *CREATE_PROTECTED_BUCKET_FIELDS,
        ]

    def validate(self, attrs):
        rejected = {
            field: gettext("Use the quantity adjustment workflow after creation.")
            for field in CREATE_PROTECTED_BUCKET_FIELDS
            if field in self.initial_data
        }
        if any(self.initial_data[field] not in (0, "0") for field in rejected):
            raise serializers.ValidationError({
                "detail": gettext("New items cannot start with stock in workflow-owned buckets."),
                "code": "invalid_initial_stock",
                **rejected,
            })
        if rejected:
            raise serializers.ValidationError(rejected)
        self.validate_price(attrs)
        total = attrs.get("total_quantity", attrs.get("available_quantity", 0))
        available = attrs.get("available_quantity", total)
        if available != total:
            raise serializers.ValidationError({
                "detail": gettext("New items must start with all stock available."),
                "code": "invalid_initial_stock",
            })
        if "needs_fix_quantity" in self.initial_data:
            try:
                shelf_count = serializers.IntegerField(min_value=0, max_value=MAX_STOCK_QUANTITY).run_validation(
                    self.initial_data["needs_fix_quantity"]
                )
            except serializers.ValidationError as exc:
                raise serializers.ValidationError({"needs_fix_quantity": exc.detail}) from exc
            if shelf_count:
                raise serializers.ValidationError({
                    "detail": gettext("New items cannot start with stock on the fix shelf."),
                    "code": "invalid_initial_stock",
                })
        attrs.update(total_quantity=total, available_quantity=available)
        return attrs

    def create(self, validated_data):
        # makerspace is injected by the caller's save(): the admin view passes
        # makerspace_id, the procurement move-to-inventory path passes a makerspace
        # instance. Support both so the shared serializer works for either caller.
        makerspace = validated_data.get("makerspace")
        if makerspace is None:
            makerspace = Makerspace.objects.get(pk=validated_data["makerspace_id"])
        with transaction.atomic():
            makerspace = require_module_locked(makerspace, "staff_admin")
            if validated_data.get("tracking_mode") == TrackingMode.INDIVIDUAL:
                try:
                    require_module_locked(makerspace, "asset_units")
                except SurfaceOff as exc:
                    raise serializers.ValidationError({
                        "detail": gettext("Enable asset units before creating an individually tracked item."),
                        "code": "module_disabled",
                        "module": "asset_units",
                    }) from exc
                from apps.inventory.tracking_conversion import MAX_CONVERSION_UNITS
                if validated_data.get("total_quantity", 0) > MAX_CONVERSION_UNITS:
                    raise serializers.ValidationError({
                        "detail": gettext("An item can start with at most {limit} units.").format(
                            limit=MAX_CONVERSION_UNITS,
                        ),
                        "code": "conversion_unit_limit",
                    })
            if validated_data.get("kit_components"):
                require_feature(makerspace, "loans.kit_checklist")
            if validated_data.get("is_consumable"):
                require_feature(makerspace, "inventory.consumables")
            limits.check_quota(makerspace, "products", adding=1)
            product = super().create(validated_data)
            if product.tracking_mode == TrackingMode.INDIVIDUAL and product.total_quantity:
                # Decision 1091: an individual item's stock is its units, so starting stock becomes units.
                from apps.inventory.tracking_conversion import add_units
                add_units(product, product.total_quantity)
            return product


class InventoryProductAdminUpdateSerializer(InventoryProductAdminSerializer):
    expected_updated_at = serializers.DateTimeField(
        required=False, write_only=True, help_text="The updated_at value from when the edit form opened.",
    )

    class Meta(InventoryProductAdminSerializer.Meta):
        fields = [*InventoryProductAdminSerializer.Meta.fields, "expected_updated_at"]
        read_only_fields = [
            *InventoryProductAdminSerializer.Meta.read_only_fields,
            *QUANTITY_BUCKET_FIELDS,
        ]

    def validate(self, attrs):
        rejected = {
            field: "Use the quantity adjustment workflow."
            for field in QUANTITY_BUCKET_FIELDS
            if field in self.initial_data
        }
        if rejected:
            raise serializers.ValidationError(rejected)
        if attrs.get("tracking_mode", self.instance.tracking_mode) != self.instance.tracking_mode:
            from apps.inventory.tracking_conversion_blockers import TrackingConversionRefused
            raise TrackingConversionRefused(
                "use_conversion_action",
                gettext("Tracking mode cannot be edited directly. Use the convert-tracking action so units are created or collapsed safely."),
            )
        self.validate_price(attrs)
        return attrs

    def update(self, instance, validated_data):
        expected_updated_at = validated_data.pop("expected_updated_at", None)
        with transaction.atomic():
            space = require_module_locked(instance.makerspace_id, "staff_admin")
            instance = InventoryProduct.objects.select_for_update().get(pk=instance.pk, makerspace=space)
            if expected_updated_at is not None and instance.updated_at != expected_updated_at:
                from apps.inventory.tracking_conversion_blockers import TrackingConversionRefused
                raise TrackingConversionRefused(
                    "stale_inventory_version",
                    gettext("This inventory item changed while you were editing it. Reload it before saving again."),
                )
            if "kit_components" in validated_data:
                require_feature(space, "loans.kit_checklist")
            if "is_consumable" in validated_data and validated_data["is_consumable"] != instance.is_consumable:
                require_feature(space, "inventory.consumables")
                if instance.issued_quantity or instance.reserved_quantity:
                    # Decision 1138: a consumable is logged as used, never lent; flipping while stock is out would
                    # strand the open loan/reservation under the other rules.
                    from apps.inventory.tracking_conversion_blockers import TrackingConversionRefused
                    raise TrackingConversionRefused(
                        "consumable_toggle_blocked",
                        gettext("Stock of this item is issued or reserved. Return or release it before changing whether it is a consumable."),
                        [{"code": "issued", "detail": "", "count": instance.issued_quantity},
                         {"code": "reserved", "detail": "", "count": instance.reserved_quantity}],
                    )
            if validated_data.get("is_archived") is True and not instance.is_archived:
                from apps.inventory.tracking_conversion_blockers import TrackingConversionRefused, archive_blockers
                blockers = archive_blockers(instance)
                if blockers:
                    raise TrackingConversionRefused(
                        "archive_blocked",
                        gettext("This item is still in use. Resolve the listed loans, reservations or requests before archiving."),
                        blockers,
                    )
            if validated_data.get("is_archived") is False and instance.is_archived:
                limits.check_quota(space, "products", adding=1)
                # Restoring a product also restores its assets to the counter.
                # The same tenant lock covers both checks and the update.
                assets = instance.assets.filter(makerspace=space).exclude(status=InventoryAsset.Status.RETIRED).count()
                if assets:
                    limits.check_quota(space, "assets", adding=assets)
            return super().update(instance, validated_data)


from .serializers_inventory_categories import CategoryAdminSerializer  # noqa: E402,F401  (re-export)
