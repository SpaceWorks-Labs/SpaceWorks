from django.contrib import admin
from django.db import transaction
from django.utils.safestring import mark_safe
from unfold.admin import ModelAdmin

from apps.audit import services as audit
from apps.boxes.models import QrCode
from apps.boxes.qr_lookup import label_value
from apps.boxes.qr_render import render_qr_label_svg
from apps.inventory.models import InventoryAsset
from apps.makerspaces.admin_limits import CapacityAdminMixin
from config.admin_access import SuperuserOnlyModelAdmin
from django.utils.translation import gettext_lazy


@admin.register(InventoryAsset)
class InventoryAssetAdmin(CapacityAdminMixin, SuperuserOnlyModelAdmin, ModelAdmin):
    quota_key = "assets"
    capacity_lock_role = "write"
    list_display = ("asset_tag", "product", "makerspace", "box", "status", "updated_at")
    list_filter = ("makerspace", "status")
    search_fields = ("asset_tag", "serial_number", "product__name")
    autocomplete_fields = ("makerspace", "product", "box")
    list_select_related = ("makerspace", "product", "box")
    readonly_fields = ("qr_preview", "makerspace", "product", "status", "box")

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @transaction.atomic
    def save_model(self, request, obj, form, change):
        if form.changed_data:
            self.admit_written_spaces(obj)
            obj.save(update_fields=[*form.changed_data, "updated_at"])
            audit.record(request.user, "inventory.asset_updated", makerspace=obj.makerspace, target=obj,
                         meta={"fields": sorted(form.changed_data), "product_id": obj.product_id})

    def qr_preview(self, obj):
        if not obj or not obj.pk:
            return "(save first)"
        qr = QrCode.objects.filter(
            target_type=QrCode.TargetType.ASSET,
            target_id=obj.pk,
            makerspace=obj.makerspace,
            status=QrCode.Status.ACTIVE,
        ).first()
        if not qr:
            return "(no active QR)"
        return mark_safe(render_qr_label_svg(label_value(qr), obj.asset_tag))

    qr_preview.short_description = gettext_lazy("QR preview")
