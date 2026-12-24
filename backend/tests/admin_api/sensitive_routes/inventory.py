"""Staff routes of `inventory` that return money, personal details or a stored file (see the package)."""

ROWS = {
    "inventory.reorder_views.ReorderDraftView.post": "money,person | permission",
    "inventory.views_consumable_sources.ConsumableSourceListView.get": "money,person | permission",
    "inventory.views_consumables.ConsumableUseView.post": "money,person | permission",
}
