from django.contrib import admin
from django.contrib import messages
from django.contrib.admin.utils import unquote
from django.core.exceptions import PermissionDenied
from django.core.exceptions import ValidationError as DjangoValidationError
from django.shortcuts import redirect
from rest_framework.exceptions import ValidationError as DRFValidationError
from django.template.response import TemplateResponse
from django.urls import path, reverse
from unfold.admin import ModelAdmin, TabularInline

from apps.makerspaces.guards import SurfaceOff, require_module
from apps.operations import services
from apps.operations.exceptions import OperationsInvalidTransition
from apps.operations.admin_forms import StockTransferAdminForm, StocktakeCountAdminForm
from apps.operations.models import (
    InventoryAdjustment,
    StockTransfer,
    StockTransferLine,
    StocktakeLine,
    StocktakeSession,
)
from apps.makerspaces.admin_limits import form_limit_error
from apps.managed_hosting.extra_quotas import ExtraQuotaReached
from config.admin_access import SuperuserOnlyModelAdmin

# Imported for its `@admin.register` side effect (the split pattern from CLAUDE.md).
from apps.operations import admin_report_schedules  # noqa: F401,E402
from apps.operations import admin_scheduling  # noqa: F401,E402
from django.utils.translation import gettext_lazy


class StockTransferLineInline(TabularInline):
    # Transfer lines are created by services.apply_stock_transfer with the parent transfer.
    model = StockTransferLine
    extra = 0
    can_delete = False
    readonly_fields = ("transfer", "product", "asset", "quantity", "from_status", "to_status", "notes")
    fields = readonly_fields

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(StockTransfer)
class StockTransferAdmin(SuperuserOnlyModelAdmin, ModelAdmin):
    # Transfers are created by services.apply_stock_transfer; the admin add view
    # must never fall through to Django's normal ORM save path.
    list_display = ("id", "makerspace", "source_container", "destination_container", "status", "created_at")
    list_filter = ("status", "makerspace")
    search_fields = ("makerspace__name",)
    readonly_fields = (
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
    )
    fields = readonly_fields
    inlines = (StockTransferLineInline,)

    def get_urls(self):
        return [
            path(
                "add/",
                self.admin_site.admin_view(self.add_transfer_view),
                name="operations_stocktransfer_add",
            ),
        ] + super().get_urls()

    def has_add_permission(self, request):
        return self._has_superuser_access(request)

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def add_transfer_view(self, request):
        if not self.has_add_permission(request):
            raise PermissionDenied
        if request.method != "POST":
            return self._add_transfer(request)
        return self.repair_write(request, lambda: self._add_transfer(request))

    def _add_transfer(self, request):
        form = StockTransferAdminForm(request.POST or None)
        if request.method == "POST" and form.is_valid():
            makerspace = form.cleaned_data["source_makerspace"]
            try:
                transfer = services.apply_stock_transfer(
                    request.user,
                    makerspace,
                    form.service_payload(),
                )
            except ExtraQuotaReached as exc:
                form.add_error(None, form_limit_error(exc))
            except DRFValidationError as exc:
                if isinstance(exc.detail, dict) and str(exc.detail.get("code")) in {
                    "limit_reached", "plan_limit_reached",
                }:
                    form.add_error(None, form_limit_error(exc))
                else:
                    form.add_error(None, exc)
            except (DjangoValidationError, SurfaceOff) as exc:
                form.add_error(None, exc)
            else:
                self.message_user(
                    request,
                    f"Created stock transfer #{transfer.pk}.",
                    level=messages.SUCCESS,
                )
                return redirect(reverse("admin:operations_stocktransfer_changelist"))

        return TemplateResponse(
            request,
            "admin/operations/stock_transfer_add.html",
            {
                **self.admin_site.each_context(request),
                "title": "Create stock transfer",
                "opts": self.model._meta,
                "form": form,
            },
        )


class StocktakeLineInline(TabularInline):
    model = StocktakeLine
    extra = 0
    can_delete = False
    readonly_fields = (
        "stocktake",
        "product",
        "asset",
        "container",
        "expected_quantity",
        "counted_quantity",
        "variance_quantity",
        "condition",
        "notes",
    )
    fields = readonly_fields

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(StocktakeSession)
class StocktakeSessionAdmin(SuperuserOnlyModelAdmin, ModelAdmin):
    readonly_fields = tuple(field.name for field in StocktakeSession._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return obj is None and super().has_change_permission(request, obj)

    actions = ["complete_selected", "approve_selected", "apply_adjustments_selected"]
    list_display = ("id", "makerspace", "container", "status", "started_at", "approved_at")
    list_filter = ("status", "makerspace")
    search_fields = ("makerspace__name",)
    inlines = (StocktakeLineInline,)

    def get_urls(self):
        return [
            path(
                "<path:object_id>/count/",
                self.admin_site.admin_view(self.count_line_view),
                name="operations_stocktakesession_count",
            ),
        ] + super().get_urls()

    @admin.action(description=gettext_lazy("Complete selected stocktakes"))
    def complete_selected(self, request, queryset):
        self._run_stocktake_action(request, queryset, services.complete_stocktake, "Completed")

    @admin.action(description=gettext_lazy("Approve selected stocktakes"))
    def approve_selected(self, request, queryset):
        self._run_stocktake_action(request, queryset, services.approve_stocktake, "Approved")

    @admin.action(description=gettext_lazy("Apply selected stocktake adjustments"))
    def apply_adjustments_selected(self, request, queryset):
        self._run_stocktake_action(request, queryset, services.apply_stocktake_adjustments, "Applied adjustments for")

    def _run_stocktake_action(self, request, queryset, service_func, success_label):
        success_count = 0
        for stocktake in queryset:
            try:
                service_func(request.user, stocktake)
            except (DRFValidationError, DjangoValidationError, SurfaceOff, OperationsInvalidTransition) as exc:
                self.message_user(request, f"{stocktake.pk}: {exc}", level=messages.ERROR)
            else:
                success_count += 1

        if success_count:
            self.message_user(request, f"{success_label} {success_count} stocktake(s).", level=messages.SUCCESS)

    def count_line_view(self, request, object_id):
        if request.method != "POST":
            return self._count_line(request, object_id)
        return self.repair_write(request, lambda: self._count_line(request, object_id))

    def _count_line(self, request, object_id):
        stocktake = self.get_object(request, unquote(object_id))
        if stocktake is None:
            self.message_user(request, gettext_lazy("Stocktake was not found."), level=messages.ERROR)
            return redirect(reverse("admin:operations_stocktakesession_changelist"))
        if not self.has_change_permission(request):
            raise PermissionDenied
        try:
            require_module(stocktake.makerspace, "stocktake")
        except SurfaceOff as exc:
            self.message_user(request, exc.message, level=messages.ERROR)
            return redirect(reverse("admin:operations_stocktakesession_change", args=[stocktake.pk]))
        if stocktake.status not in {StocktakeSession.Status.DRAFT, StocktakeSession.Status.COUNTING}:
            self.message_user(
                request,
                "Count lines can only be added while a stocktake is draft or counting.",
                level=messages.ERROR,
            )
            return redirect(reverse("admin:operations_stocktakesession_change", args=[stocktake.pk]))

        form = StocktakeCountAdminForm(request.POST or None, stocktake=stocktake)
        if request.method == "POST" and form.is_valid():
            try:
                line = services.add_stocktake_line(
                    request.user,
                    stocktake,
                    form.cleaned_data["_validated_payload"],
                )
            except (DRFValidationError, DjangoValidationError, SurfaceOff, OperationsInvalidTransition) as exc:
                form.add_error(None, exc)
            else:
                self.message_user(
                    request,
                    f"Counted stocktake line #{line.pk}.",
                    level=messages.SUCCESS,
                )
                return redirect(reverse("admin:operations_stocktakesession_change", args=[stocktake.pk]))

        return TemplateResponse(
            request,
            "admin/operations/stocktake_count.html",
            {
                **self.admin_site.each_context(request),
                "title": "Count stocktake line",
                "opts": self.model._meta,
                "stocktake": stocktake,
                "form": form,
            },
        )


@admin.register(InventoryAdjustment)
class InventoryAdjustmentAdmin(SuperuserOnlyModelAdmin, ModelAdmin):
    list_display = ("id", "makerspace", "product", "asset", "delta_available", "delta_damaged", "delta_lost", "created_at")
    list_filter = ("makerspace",)
    search_fields = ("product__name", "makerspace__name")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


from .admin_qr_batches import QrPrintBatchAdmin, QrPrintBatchItemInline  # noqa: F401,E402
