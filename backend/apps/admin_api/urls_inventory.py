from django.urls import path

from apps.admin_api import views
from apps.admin_api.views_assets import InventoryAssetRetireView
from apps.inventory.reorder_views import ReorderSuggestionsView, ReorderDraftView
from apps.inventory.views_consumables import ConsumableListView, ConsumableUseView
from apps.inventory.views_consumable_sources import ConsumableSourceListView
from apps.operations.views_consumable_shortages import PlannedShortageListView


urlpatterns = [
    path("makerspace/<int:makerspace_id>/consumables/<int:pk>/equipment-sources", ConsumableSourceListView.as_view(), name="admin-consumable-equipment-sources"),
    path("makerspace/<int:makerspace_id>/inventory/reorder-suggestions", ReorderSuggestionsView.as_view(), name="admin-reorder-suggestions"),
    path("makerspace/<int:makerspace_id>/inventory/reorder-draft", ReorderDraftView.as_view(), name="admin-reorder-draft"),
    path("makerspace/<int:makerspace_id>/consumables", ConsumableListView.as_view(), name="admin-consumables"),
    # Open item C25: upcoming events/bookings short of planned consumables.
    path("makerspace/<int:makerspace_id>/consumables/planned-shortages", PlannedShortageListView.as_view(), name="admin-consumable-planned-shortages"),
    path("makerspace/<int:makerspace_id>/consumables/<int:pk>/use", ConsumableUseView.as_view(), name="admin-consumable-use"),
    path(
        "makerspace/<int:makerspace_id>/inventory",
        views.InventoryListCreateView.as_view(),
        name="admin-inventory",
    ),
    path(
        "makerspace/<int:makerspace_id>/inventory/export",
        views.InventoryExportView.as_view(),
        name="admin-inventory-export",
    ),
    path("inventory/<int:pk>", views.InventoryDetailView.as_view(), name="admin-inventory-detail"),
    path("inventory/<int:pk>/convert-tracking", views.InventoryConvertTrackingView.as_view(), name="admin-inventory-convert-tracking"),
    path("inventory/<int:pk>/qr-history", views.ProductQrHistoryView.as_view(), name="admin-inventory-qr-history"),
    path("inventory/<int:product_pk>/assets", views.InventoryAssetListView.as_view(), name="admin-inventory-assets"),
    path("assets/<int:pk>", views.InventoryAssetDetailView.as_view(), name="admin-inventory-asset-detail"),
    path("assets/<int:pk>/fix-status", views.InventoryAssetStatusActionView.as_view(), name="admin-inventory-asset-fix-status"),
    path("assets/<int:pk>/retire", InventoryAssetRetireView.as_view(), name="admin-inventory-asset-retire"),
    path("assets/<int:pk>/qr-history", views.AssetQrHistoryView.as_view(), name="admin-inventory-asset-qr-history"),
    path(
        "inventory/<int:pk>/image",
        views.InventoryProductImageView.as_view(),
        name="admin-inventory-image",
    ),
    path(
        "inventory/needs-fix",
        views.NeedsFixShelfListView.as_view(),
        name="admin-needs-fix-shelf",
    ),
    path(
        "inventory/<int:pk>/needs-fix",
        views.NeedsFixActionView.as_view(),
        name="admin-needs-fix-action",
    ),
    path(
        "inventory/<int:pk>/lending-history",
        views.InventoryLendingHistoryView.as_view(),
        name="admin-inventory-lending-history",
    ),
    path(
        "inventory/<int:pk>/adjust-quantity",
        views.InventoryQuantityAdjustmentView.as_view(),
        name="admin-inventory-adjust-quantity",
    ),
    path(
        "makerspace/<int:makerspace_id>/categories",
        views.CategoryListCreateView.as_view(),
        name="admin-categories",
    ),
    path(
        "categories/<int:pk>",
        views.CategoryDetailView.as_view(),
        name="admin-category-detail",
    ),
    path(
        "makerspace/<int:makerspace_id>/inventory/import/preview",
        views.BulkImportPreviewView.as_view(),
        name="inventory-import-preview",
    ),
    path(
        "makerspace/<int:makerspace_id>/inventory/import/apply",
        views.BulkImportApplyView.as_view(),
        name="inventory-import-apply",
    ),
    path(
        "makerspace/<int:makerspace_id>/inventory/import/sheet",
        views.BulkImportSheetView.as_view(),
        name="inventory-import-sheet",
    ),
    path(
        "makerspace/<int:makerspace_id>/inventory/import/jobs",
        views.BulkImportJobListCreateView.as_view(),
        name="inventory-import-jobs",
    ),
    path(
        "makerspace/<int:makerspace_id>/inventory/import/jobs/<int:job_id>",
        views.BulkImportJobDetailView.as_view(),
        name="inventory-import-job-detail",
    ),
]
