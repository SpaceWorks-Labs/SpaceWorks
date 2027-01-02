"""CENSUS-D07-8: 47 corrected non-exception operations (decision 593).

The role matrix now requires exact (403, permission_denied) with no xfail.
Keep this table as the reviewed fix inventory; source lines below identify the
original defect sites, not current line positions. Runtime verification of the
product corrections belongs to the orchestrator. This table never determines
role verdicts or supplies coverage for a failed control/construction gap.
"""

ROWS = (
    ("apps.admin_api.views_assets.InventoryAssetDetailView", "PATCH", "apps/admin_api/views_assets.py:66"),
    ("apps.admin_api.views_inventory_products.InventoryDetailView", "PATCH", "apps/admin_api/views_inventory_products.py:122"),
    ("apps.admin_api.views_categories.CategoryDetailView", "GET PATCH DELETE", "apps/admin_api/views_categories.py:63"),
    ("apps.admin_api.views_inventory_products.InventoryQuantityAdjustmentView", "POST", "apps/admin_api/views_inventory_products.py:159"),
    ("apps.admin_api.views_assets.InventoryAssetListView", "GET", "apps/admin_api/views_assets.py:39"),
    ("apps.admin_api.views_assets.InventoryAssetStatusActionView", "POST", "apps/admin_api/views_assets.py:129"),
    ("apps.admin_api.views_inventory_images.InventoryProductImageView", "POST PUT DELETE", "apps/admin_api/views_inventory_images.py:33"),
    ("apps.admin_api.views_qr_history.ProductQrHistoryView", "GET", "apps/admin_api/views_qr_history.py:40"),
    ("apps.admin_api.views_qr_history.AssetQrHistoryView", "GET", "apps/admin_api/views_qr_history.py:70"),
    ("apps.presence.views_staff.PresenceRosterView", "GET", "apps/presence/views_staff.py:26"),
    ("apps.presence.views_staff.StaffPresenceStartView", "POST", "apps/presence/views_staff.py:26"),
    ("apps.presence.views_staff.StaffPresenceEndView", "POST", "apps/presence/views_staff.py:26"),
    ("apps.presence.views_staff.PresencePrivacyView", "GET PATCH", "apps/presence/views_staff.py:26"),
    ("apps.shop.views_staff_catalogue.ShopProductListView", "GET POST", "apps/shop/gates.py:60"),
    ("apps.shop.views_staff_catalogue.ShopProductDetailView", "GET PATCH DELETE", "apps/shop/gates.py:60"),
    ("apps.shop.views_staff_catalogue.ShopVariantDetailView", "DELETE", "apps/shop/gates.py:60"),
    ("apps.shop.views_staff_catalogue.ShopVariantStockView", "POST", "apps/shop/gates.py:60"),
    ("apps.shop.views_staff_catalogue.ShopMovementListView", "GET", "apps/shop/gates.py:60"),
    ("apps.shop.views_staff_catalogue.ShopSettingsView", "GET", "apps/shop/gates.py:60"),
    ("apps.shop.views_staff_pos.ShopPosQuoteView", "POST", "apps/shop/gates.py:60"),
    ("apps.shop.views_staff_pos.ShopPosSaleView", "POST", "apps/shop/gates.py:60"),
    ("apps.shop.views_staff_pos.ShopMemberLookupView", "GET", "apps/shop/gates.py:60"),
    ("apps.shop.views_staff_pos.ShopCashSessionListView", "GET POST", "apps/shop/gates.py:60"),
    ("apps.shop.views_staff_pos.ShopCashSessionCloseView", "POST", "apps/shop/gates.py:60"),
    ("apps.shop.views_staff_pos.ShopCashSessionConfirmView", "POST", "apps/shop/gates.py:60"),
    ("apps.shop.views_staff_pos.ShopReportView", "GET", "apps/shop/gates.py:60"),
    ("apps.shop.views_staff_orders.ShopOrderListView", "GET", "apps/shop/gates.py:60"),
    ("apps.shop.views_staff_orders.ShopOrderDetailView", "GET", "apps/shop/gates.py:60"),
    ("apps.shop.views_staff_orders.ShopOrderReadyView", "POST", "apps/shop/gates.py:60"),
    ("apps.shop.views_staff_orders.ShopOrderMovePickupView", "POST", "apps/shop/gates.py:60"),
    ("apps.shop.views_staff_orders.ShopOrderCollectView", "POST", "apps/shop/gates.py:60"),
    ("apps.shop.views_staff_orders.ShopOrderTakePaymentView", "POST", "apps/shop/gates.py:60"),
    ("apps.shop.views_staff_orders.ShopOrderCancelView", "POST", "apps/shop/gates.py:60"),
    ("apps.shop.views_staff_orders.ShopOrderReturnView", "POST", "apps/shop/gates.py:60"),
    ("apps.shop.views_staff_orders.ShopOrderReceiptView", "GET POST", "apps/shop/gates.py:60"),
    ("apps.shop.views_event_offers.ShopEventOfferListView", "GET", "apps/shop/gates.py:60"),
    ("apps.shop.views_event_offers.ShopEventOfferDetailView", "PUT", "apps/shop/gates.py:60"),
)

D07_8 = {(callback, method): source for callback, methods, source in ROWS for method in methods.split()}
assert len(D07_8) == sum(len(methods.split()) for _, methods, _ in ROWS), "Duplicate D07-8 operation"
