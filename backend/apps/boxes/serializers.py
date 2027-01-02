from django.utils.translation import gettext
from django.http import Http404
from rest_framework import serializers
from rest_framework.validators import UniqueValidator
from django.core.exceptions import ValidationError as ModelValidationError
from django.db import IntegrityError, transaction

from apps.accounts import concealed_fields, rbac
from apps.accounts.bare_lookup import get_or_bare_404
from apps.boxes.models import Box, QrCode, QrScanEvent
from apps.inventory.models import InventoryAsset, InventoryProduct
from apps.inventory.kit_serializers import KitDefinitionField
from apps.managed_hosting.extra_quotas import check_extra_quota
from apps.makerspaces.guards import require_feature, require_module_locked


def validate_label_in_makerspace(space, label, *, excluding=None):
    rows = Box.objects.filter(makerspace=space, label=label)
    if excluding is not None:
        rows = rows.exclude(pk=excluding)
    if rows.exists():
        raise serializers.ValidationError({
            "label": [gettext("This makerspace already has a container with this label.")],
            "code": "duplicate_container_label",
        }, code="duplicate_container_label")


class BoxSerializer(serializers.ModelSerializer):
    kit_components = KitDefinitionField(required=False)
    qr_code_id = serializers.SerializerMethodField()

    class Meta:
        model = Box
        fields = [
            "id",
            "makerspace",
            "parent",
            "code",
            "label",
            "location",
            "description",
            "kit_components",
            "is_active",
            "qr_code_id",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "makerspace", "code", "created_at", "updated_at"]
        extra_kwargs = {"description": {"max_length": 10000}}  # TextField: same bound as CreateBoxQrSerializer

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        request = self.context.get("request")
        # No request in context: no parent resolves (fail closed); a foreign or missing id answers the same 404.
        scoped = rbac.scope_by_action(request.user, rbac.Action.MANAGE_QR, Box.objects.all()) if request else Box.objects.none()
        self.fields["parent"] = concealed_fields.ConcealedPrimaryKeyRelatedField(queryset=scoped, required=False, allow_null=True)

    @transaction.atomic
    def update(self, instance, validated_data):
        space = require_module_locked(instance.makerspace_id, "containers")
        instance = Box.objects.select_for_update().get(pk=instance.pk, makerspace=space)
        if "kit_components" in validated_data:
            require_feature(space, "loans.kit_checklist")
        if "label" in validated_data:
            validate_label_in_makerspace(space, validated_data["label"], excluding=instance.pk)
        if not instance.is_active and validated_data.get("is_active"):
            check_extra_quota(space, "boxes")
        for field, value in validated_data.items():
            setattr(instance, field, value)
        try:
            instance.full_clean()
        except ModelValidationError as exc:
            raise serializers.ValidationError(exc.message_dict) from exc
        instance.save(update_fields=[*validated_data, "updated_at"])
        return instance

    def get_qr_code_id(self, obj) -> int | None:
        # Every box gets an active BOX QrCode at creation. Surfacing its id lets
        # QR-management flows (e.g. adding a box to a print batch) reference the
        # code directly instead of going through the scanner-gated resolve view.
        if hasattr(obj, "_active_qr_code_id"):
            return obj._active_qr_code_id
        qr = (
            QrCode.objects.filter(
                makerspace_id=obj.makerspace_id,
                target_type=QrCode.TargetType.BOX,
                target_id=obj.id,
                status=QrCode.Status.ACTIVE,
            )
            .order_by("id")
            .first()
        )
        return qr.id if qr else None


class QrCodeSerializer(serializers.ModelSerializer):
    class Meta:
        model = QrCode
        fields = [
            "id",
            "makerspace",
            "payload",
            "source",
            "external_value",
            "target_type",
            "target_id",
            "status",
            "created_at",
            "updated_at",
            "revoked_at",
        ]
        read_only_fields = [
            "id", "payload", "source", "external_value", "status", "created_at", "updated_at", "revoked_at",
        ]


class CreateBoxQrSerializer(serializers.Serializer):
    makerspace_id = serializers.IntegerField(min_value=1, max_value=9223372036854775807)
    label = serializers.CharField(max_length=200)
    location = serializers.CharField(required=False, allow_blank=True, max_length=200)
    description = serializers.CharField(required=False, allow_blank=True, max_length=10000)
    parent_id = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=9223372036854775807)

    def create(self, validated_data):
        validated_data.pop("makerspace_id", None)
        validated_data.pop("parent_id", None)
        duplicates = rbac.scope_by_action(
            self.context["request"].user, rbac.Action.MANAGE_QR, Box.objects.all(),
        ).filter(makerspace=validated_data["makerspace"], label=validated_data["label"])
        if duplicates.exists():
            raise serializers.ValidationError({"label": [UniqueValidator.message]}, code="unique")
        try:
            with transaction.atomic():
                return Box.objects.create(**validated_data)
        except IntegrityError as exc:
            if getattr(getattr(exc.__cause__, "diag", None), "constraint_name", None) != "uniq_box_label_per_makerspace":
                raise
            raise serializers.ValidationError({"label": [UniqueValidator.message]}, code="unique") from exc


class CreateToolQrSerializer(serializers.Serializer):
    makerspace_id = serializers.IntegerField(min_value=1, max_value=9223372036854775807)
    product_id = serializers.IntegerField(required=False, min_value=1, max_value=9223372036854775807)
    asset_id = serializers.IntegerField(required=False, min_value=1, max_value=9223372036854775807)
    box_id = serializers.IntegerField(
        required=False, min_value=1, max_value=9223372036854775807,
        help_text="A box (container). One whose code was revoked gets a new code; the old code stays revoked.")

    def validate(self, attrs):
        if len([key for key in ("product_id", "asset_id", "box_id") if attrs.get(key)]) != 1:
            raise serializers.ValidationError(gettext("Provide exactly one of product_id, asset_id or box_id."))
        return attrs


class QrScanSerializer(serializers.Serializer):
    payload = serializers.CharField(max_length=2048)
    context = serializers.ChoiceField(choices=[
        QrScanEvent.Context.ISSUE,
        QrScanEvent.Context.RETURN,
        QrScanEvent.Context.INVENTORY_CHECK,
    ])
    request_id = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=9223372036854775807)
    makerspace_id = serializers.IntegerField(
        required=False, help_text="Disambiguates an external label value held by several of your spaces.", min_value=1, max_value=9223372036854775807,
    )


class QrScanResultSerializer(serializers.Serializer):
    qr = QrCodeSerializer()
    target = serializers.DictField()
    scan_id = serializers.IntegerField()


class QrResolveSerializer(serializers.Serializer):
    payload = serializers.CharField(max_length=2048)
    makerspace_id = serializers.IntegerField(
        required=False,
        help_text=(
            "The makerspace being scanned in. External label values are unique only per "
            "makerspace, so a staff member with several spaces sends this to disambiguate."
        ), min_value=1, max_value=9223372036854775807,
    )


class QrActiveLoanSerializer(serializers.Serializer):
    request_id = serializers.IntegerField()
    loan_id = serializers.IntegerField(allow_null=True, required=False,
                                       help_text="The self-checkout or direct loan; null for a reviewed loan.")
    source = serializers.ChoiceField(choices=["reviewed", "self_checkout", "direct"], required=False,
                                     help_text="Which return surface takes this tool back.")
    borrower_display = serializers.CharField()
    due_at = serializers.DateTimeField(allow_null=True)


class QrResolveResultSerializer(serializers.Serializer):
    qr = QrCodeSerializer()
    target = serializers.DictField()
    allowed_actions = serializers.ListField(child=serializers.CharField())
    active_loan = QrActiveLoanSerializer(allow_null=True, required=False)


class QrLabelSerializer(serializers.Serializer):
    payload = serializers.CharField()
    svg = serializers.CharField(help_text="The printable label as an SVG document.")
    target = serializers.DictField(help_text="What the QR points at: type, id and a label.")


class QrRebindTargetSerializer(serializers.Serializer):
    target_type = serializers.ChoiceField(
        choices=[QrCode.TargetType.PRODUCT, QrCode.TargetType.ASSET]
    )
    target_id = serializers.IntegerField(min_value=1, max_value=9223372036854775807)
    destination_makerspace_id = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=9223372036854775807)
    destination_product_id = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=9223372036854775807)
    # Cap to the smaller target column (asset_tag is 100, product name 200) so an
    # overlong rename returns a clean 400 instead of a DB-level error at save.
    new_name = serializers.CharField(required=False, allow_blank=True, max_length=100)


class QrRebindResultSerializer(serializers.Serializer):
    qr = QrCodeSerializer()
    target = serializers.DictField()


def qr_target_payload(qr):
    if qr.target_type == QrCode.TargetType.MEMBER_CARD:
        # Never a person from the generic scanner: VIEW_INVENTORY must not resolve identity.
        raise Http404
    if qr.target_type == QrCode.TargetType.BOX:
        box = get_or_bare_404(Box, pk=qr.target_id, makerspace_id=qr.makerspace_id)
        return {"type": "box", "id": box.id, "label": box.label, "code": box.code}
    if qr.target_type == QrCode.TargetType.ASSET:
        asset = get_or_bare_404(
            InventoryAsset.objects.select_related("product"), pk=qr.target_id, makerspace_id=qr.makerspace_id,
            product__makerspace_id=qr.makerspace_id,
        )
        return {
            "type": "asset",
            "id": asset.id,
            "asset_tag": asset.asset_tag,
            "product": asset.product.name,
            "product_id": asset.product_id,
            "status": asset.status,
        }
    if qr.target_type != QrCode.TargetType.PRODUCT:
        raise Http404
    product = get_or_bare_404(InventoryProduct, pk=qr.target_id, makerspace_id=qr.makerspace_id)
    return {"type": "product", "id": product.id, "name": product.name}
