"""Staff routes of `managed_hosting` that return money, personal details or a stored file (see the package)."""

ROWS = {
    "managed_hosting.views_limit_defaults.SpaceLimitsUsageView.get": "money | permission",
    "managed_hosting.views_space.SpaceInvoiceCheckoutView.post": ("money | unit",
        "The space's hosting bill is the whole space's."),
    "managed_hosting.views_space.SpaceInvoiceListView.get": "money | permission",
    "managed_hosting.views_space.SpaceInvoiceListView.patch": ("money | unit",
        "The space's hosting bill is the whole space's."),
    "managed_hosting.views_space.SpacePlanUsageView.get": "money,person | permission",
}
