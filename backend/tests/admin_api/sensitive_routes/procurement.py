"""Staff routes of `procurement` that return money, personal details or a stored file (see the package)."""

ROWS = {
    "procurement.views_counts.ToBuyCountsView.get": "money | permission",
    "procurement.views_items.ToBuyDetailView": "money,person | permission",
    "procurement.views_items.ToBuyDetailView.delete": "money,person | permission",
    "procurement.views_items.ToBuyDetailView.get": "money,person | permission",
    "procurement.views_items.ToBuyDetailView.patch": "money,person | permission",
    "procurement.views_items.ToBuyListCreateView.get": "money,person | permission",
    "procurement.views_items.ToBuyListCreateView.post": "money,person | permission",
    "procurement.views_items_export.ToBuyExportView.get": "person,file | permission",
    "procurement.views_move.ToBuyMoveToInventoryView.post": "money,person | permission",
    "procurement.views_move.ToBuyMoveToPrintingView.post": "money,person | permission",
    "procurement.views_move.ToBuyRefillConsumableView.post": "money,person | permission",
    "procurement.views_receipts.ToBuyReceiptDeleteView.delete": "money,file | permission",
    "procurement.views_receipts.ToBuyReceiptListCreateView.get": "money,person | permission",
    "procurement.views_receipts.ToBuyReceiptListCreateView.post": "money,person,file | permission",
    "procurement.views_receipts.ToBuyReceiptPresignView.post": "money,file | permission",
    "procurement.views_receipts.ToBuyReceiptUrlView.get": "money,file | permission",
    "procurement.views_vendors.ToBuyMarkBoughtView.post": "money,person,file | permission",
    "procurement.views_vendors.VendorDetailView.patch": "person | permission",
    "procurement.views_vendors.VendorListCreateView.get": "person | permission",
    "procurement.views_vendors.VendorListCreateView.post": "person | permission",
}
