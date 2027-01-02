from django import forms
from django.db import transaction

from apps.core.lock_order import lock_makerspace
from apps.audit import services as audit
from apps.inventory.availability_types import MAX_STOCK_QUANTITY
from apps.inventory.admin_image_uploads import PublicImageAdminForm
from apps.inventory.models import InventoryProduct


class InventoryQuantityAdjustmentForm(forms.Form):
    delta_available = forms.IntegerField(min_value=-MAX_STOCK_QUANTITY, max_value=MAX_STOCK_QUANTITY)
    delta_damaged = forms.IntegerField(min_value=-MAX_STOCK_QUANTITY, max_value=MAX_STOCK_QUANTITY)
    delta_lost = forms.IntegerField(min_value=-MAX_STOCK_QUANTITY, max_value=MAX_STOCK_QUANTITY)
    reason = forms.CharField(required=True, widget=forms.Textarea)


class NeedsFixQuantityForm(forms.Form):
    quantity = forms.IntegerField(min_value=1, max_value=MAX_STOCK_QUANTITY)


PRODUCT_WORKFLOW_FIELDS = (
    "tracking_mode", "total_quantity", "available_quantity", "reserved_quantity", "issued_quantity",
    "damaged_quantity", "lost_quantity", "needs_fix_quantity",
)


class InventoryProductAdminForm(PublicImageAdminForm):
    class Meta:
        model = InventoryProduct
        exclude = PRODUCT_WORKFLOW_FIELDS


class InventoryProductAdminGuards:
    def get_readonly_fields(self, request, obj=None):
        fields = super().get_readonly_fields(request, obj)
        if obj is not None:
            return (*fields, "makerspace", *PRODUCT_WORKFLOW_FIELDS)
        return fields

    def has_delete_permission(self, request, obj=None):
        return False

    @transaction.atomic
    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if not change or form.changed_data:
            audit.record(
                request.user, "inventory.updated" if change else "inventory.created",
                makerspace=obj.makerspace, target=obj,
            )

    def get_object(self, request, object_id, from_field=None):
        obj = super().get_object(request, object_id, from_field)
        # The history page takes a POST too and saves nothing: it runs outside a transaction, where no lock holds.
        if obj is None or request.method != "POST" or not transaction.get_connection(obj._state.db).in_atomic_block:
            return obj
        # Django saves every loaded column. Read the product under the same tenant/product
        # lock order as stock writers so a metadata edit cannot restore stale quantities.
        lock_makerspace(obj.makerspace_id, role="write", no_key=True)
        return self.get_queryset(request).select_for_update(of=("self",)).filter(pk=obj.pk).first()

