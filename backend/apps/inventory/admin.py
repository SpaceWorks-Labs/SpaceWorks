from apps.inventory.tracking_conversion_blockers import TrackingConversionRefused
from django.contrib import admin
from django.contrib import messages
from django.contrib.admin.helpers import ACTION_CHECKBOX_NAME
from django.core.exceptions import ObjectDoesNotExist, ValidationError as DjangoValidationError
from django.db import transaction
from django.http import Http404
from django.template.response import TemplateResponse
from django.urls import path
from rest_framework.exceptions import NotFound, ValidationError as DRFValidationError
from unfold.admin import ModelAdmin
from unfold.contrib.filters.admin import (
    BooleanRadioFilter,
    ChoicesDropdownFilter,
    RangeDateTimeFilter,
    RangeNumericFilter,
    RelatedDropdownFilter,
)

from apps.audit import services as audit
from apps.core.lock_order import lock_makerspaces
from apps.inventory import availability
from apps.makerspaces.guards import SurfaceOff
from apps.inventory import admin_assets  # noqa: F401
from apps.inventory.admin_bulk_import import bulk_import_view
from apps.inventory.admin_forms import (  # noqa: F401  (re-exported for existing importers)
    InventoryProductAdminForm, InventoryProductAdminGuards,
    InventoryQuantityAdjustmentForm,
    NeedsFixQuantityForm,
)
from apps.inventory.admin_image_uploads import PublicImageAdminMixin
from apps.inventory.models import Category, InventoryProduct
from apps.operations import services as operations_services
from apps.operations.serializers import AssetGenerateSerializer
from apps.makerspaces.admin_limits import CapacityAdminMixin
from config.admin_access import SuperuserOnlyModelAdmin
from django.utils.translation import gettext_lazy


@admin.register(Category)
class CategoryAdmin(SuperuserOnlyModelAdmin, ModelAdmin):
    list_display = ("name", "makerspace", "display_order", "slug")
    list_filter = (("makerspace", RelatedDropdownFilter),)
    search_fields = ("name", "slug", "makerspace__name")
    prepopulated_fields = {"slug": ("name",)}
    autocomplete_fields = ("makerspace",)
    ordering = ("display_order", "name")

    def get_readonly_fields(self, request, obj=None):
        return ("makerspace",) if obj is not None else ()


@admin.register(InventoryProduct)
class InventoryProductAdmin(InventoryProductAdminGuards, CapacityAdminMixin, PublicImageAdminMixin,
                            SuperuserOnlyModelAdmin, ModelAdmin):
    quota_key = "products"
    capacity_lock_role = "write"
    form = InventoryProductAdminForm
    image_field = "image_key"
    image_kind = "items"
    image_attach_action = "inventory.image_attached"
    image_clear_action = "inventory.image_cleared"
    actions = ["generate_qr_assets", "adjust_quantities", "repair_needs_fix", "scrap_needs_fix"]
    list_display = (
        "name",
        "category",
        "makerspace",
        "box",
        "is_public",
        "public_availability_mode",
        "available_quantity",
        "total_quantity",
        "is_archived",
        "updated_at",
    )
    list_filter = (
        ("makerspace", RelatedDropdownFilter),
        ("category", RelatedDropdownFilter),
        ("box", RelatedDropdownFilter),
        ("public_availability_mode", ChoicesDropdownFilter),
        ("is_public", BooleanRadioFilter),
        ("is_archived", BooleanRadioFilter),
        ("show_public_count", BooleanRadioFilter),
        ("available_quantity", RangeNumericFilter),
        ("total_quantity", RangeNumericFilter),
        ("updated_at", RangeDateTimeFilter),
    )
    search_fields = ("name", "description", "makerspace__name", "makerspace__slug")
    # The platform can search across spaces. Model validation keeps the saved links in one space.
    autocomplete_fields = ("makerspace", "category", "box")
    list_select_related = ("makerspace", "category", "box")
    ordering = ("name",)
    date_hierarchy = "updated_at"
    list_filter_submit = True
    list_per_page = 50
    readonly_fields = ("image_preview",)

    def get_urls(self):
        return [
            path(
                "bulk-import/",
                self.admin_site.admin_view(self.bulk_import_admin_view),
                name="inventory_inventoryproduct_bulk_import",
            ),
        ] + super().get_urls()

    def bulk_import_admin_view(self, request):
        if request.method != "POST":
            return bulk_import_view(self, request)
        return self.repair_write(request, lambda: bulk_import_view(self, request))

    @admin.action(description=gettext_lazy("Generate QR assets for selected inventory"))
    def generate_qr_assets(self, request, queryset):
        if "apply" not in request.POST:
            context = {
                **self.admin_site.each_context(request),
                "title": "Generate QR assets",
                "queryset": queryset,
                "opts": self.model._meta,
                "action_name": "generate_qr_assets",
                "action_checkbox_name": ACTION_CHECKBOX_NAME,
            }
            return TemplateResponse(request, "admin/inventory/generate_qr_assets.html", context)

        payload = {
            "count": request.POST.get("count"),
            "name_prefix": request.POST.get("name_prefix", ""),
            "create_print_batch": bool(request.POST.get("create_print_batch")),
        }
        print_batch_id = request.POST.get("print_batch_id", "").strip()
        if print_batch_id:
            payload["print_batch_id"] = print_batch_id
        serial_numbers = [
            value.strip()
            for value in request.POST.get("serial_numbers", "").replace(",", "\n").splitlines()
            if value.strip()
        ]
        if serial_numbers:
            payload["serial_numbers"] = serial_numbers

        serializer = AssetGenerateSerializer(data=payload)
        if not serializer.is_valid():
            self.message_user(request, serializer.errors, level=messages.ERROR)
            return None

        success_count = 0
        asset_count = 0
        for product in queryset:
            try:
                created, _batch = operations_services.generate_assets_with_qr(
                    request.user,
                    product,
                    serializer.validated_data,
                )
            except (DRFValidationError, DjangoValidationError, Http404, ObjectDoesNotExist,
                    SurfaceOff, TrackingConversionRefused) as exc:
                self.message_user(request, f"{product.pk}: {exc}", level=messages.ERROR)
            else:
                success_count += 1
                asset_count += len(created)

        if success_count:
            self.message_user(
                request,
                f"Generated {asset_count} QR asset(s) for {success_count} product(s).",
                level=messages.SUCCESS,
            )
        return None

    @admin.action(description=gettext_lazy("Adjust selected inventory quantities"))
    def adjust_quantities(self, request, queryset):
        if queryset.count() != 1:
            self.message_user(
                request,
                "Select exactly one inventory product to adjust quantities.",
                level=messages.ERROR,
            )
            return None

        product = queryset.first()
        if product.tracking_mode == "individual":
            self.message_user(request, "Individually tracked items change through their units, not count adjustments.", level=messages.ERROR)
            return None
        if "apply" not in request.POST:
            context = {
                **self.admin_site.each_context(request),
                "title": "Adjust inventory quantities",
                "queryset": queryset,
                "opts": self.model._meta,
                "action_name": "adjust_quantities",
                "action_checkbox_name": ACTION_CHECKBOX_NAME,
                "product": product,
            }
            return TemplateResponse(
                request,
                "admin/inventory/adjust_quantities.html",
                context,
            )

        form = InventoryQuantityAdjustmentForm(request.POST)
        if not form.is_valid():
            self.message_user(request, form.errors, level=messages.ERROR)
            return None

        data = form.cleaned_data
        try:
            locked = availability.adjust_quantities(
                product,
                delta_available=data["delta_available"],
                delta_damaged=data["delta_damaged"],
                delta_lost=data["delta_lost"],
                reason=data["reason"],
                actor=request.user,
                require_quantity_tracking=True,
            )
        except availability.InsufficientStock as exc:
            self.message_user(request, str(exc), level=messages.ERROR)
        else:
            self.message_user(
                request,
                (
                    f"Updated quantities for {locked}: available="
                    f"{locked.available_quantity}, damaged={locked.damaged_quantity}, "
                    f"lost={locked.lost_quantity}."
                ),
                level=messages.SUCCESS,
            )
        return None

    @admin.action(description=gettext_lazy("Repair units from the needs-fix shelf"))
    def repair_needs_fix(self, request, queryset):
        return self._needs_fix_action(
            request,
            queryset,
            action_name="repair_needs_fix",
            action_label="repair",
            service=availability.repair_from_needs_fix,
        )

    @admin.action(description=gettext_lazy("Scrap units from the needs-fix shelf"))
    def scrap_needs_fix(self, request, queryset):
        return self._needs_fix_action(
            request,
            queryset,
            action_name="scrap_needs_fix",
            action_label="scrap",
            service=availability.scrap_from_needs_fix,
        )

    def _needs_fix_action(self, request, queryset, *, action_name, action_label, service):
        if queryset.count() != 1:
            self.message_user(
                request,
                "Select exactly one inventory product.",
                level=messages.ERROR,
            )
            return None

        product = queryset.first()
        if "apply" not in request.POST:
            context = {
                **self.admin_site.each_context(request),
                "title": f"{action_label.title()} needs-fix units",
                "queryset": queryset,
                "opts": self.model._meta,
                "action_name": action_name,
                "action_label": action_label,
                "action_checkbox_name": ACTION_CHECKBOX_NAME,
                "product": product,
            }
            return TemplateResponse(
                request,
                "admin/inventory/needs_fix_quantity.html",
                context,
            )

        form = NeedsFixQuantityForm(request.POST)
        if not form.is_valid():
            self.message_user(request, form.errors, level=messages.ERROR)
            return None

        quantity = form.cleaned_data["quantity"]
        try:
            with transaction.atomic():
                lock_makerspaces((product.makerspace_id,), role="write", serialize=True)
                locked = service(product, quantity)
                audit.record(
                    request.user,
                    f"inventory.needs_fix_{action_label}",
                    makerspace=locked.makerspace,
                    target=locked,
                    meta={"quantity": quantity},
                )
        except (availability.InsufficientStock, NotFound) as exc:
            self.message_user(request, str(exc), level=messages.ERROR)
        else:
            self.message_user(
                request,
                f"{action_label.title()}ed {quantity} unit(s) for {locked}.",
                level=messages.SUCCESS,
            )
        return None
