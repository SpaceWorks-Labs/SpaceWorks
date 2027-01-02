"""Staff routes of `managed_hosting` that return money, personal details or a stored file (see the package)."""

ROWS = {
    "managed_hosting.views_allowances.StaffAllowancesView.get": ("money | unit",
        'Amounts of the whole space are left out for staff limited to one unit; they still see the counts.'),
    "managed_hosting.views_limit_defaults.SpaceLimitsUsageView.get": ("money | unit",
        'Amounts of the whole space are left out for staff limited to one unit; they still see the counts.'),
    "managed_hosting.views_space.SpaceInvoiceCheckoutView.post": ("money | unit",
        "The space's hosting bill is the whole space's."),
    "managed_hosting.views_space.SpaceInvoiceListView.get": ("money | unit",
        'Everyone who manages the space may read its hosting invoices. The unit check leaves out the billing contacts: who could be one, and the account ids of those chosen.'),
    "managed_hosting.views_space.SpaceInvoiceListView.patch": ("money | unit",
        "The space's hosting bill is the whole space's."),
    "managed_hosting.views_space.SpacePlanUsageView.get": ("money,person | unit",
        'Amounts of the whole space are left out for staff limited to one unit; they still see the counts.'),
}
