"""R6 lane A shard 04: device adapter admin reads, financial-year read.

* Adapter admin reads: `adapter_access.scoped_adapter` = `gate_local_action(MANAGE_DEVICES, before=require_adapters)` (the
  `machines.integrations` switch 404 first, then 403 with standing); the list route uses `authorize_staff` (switch, then
  `can(MANAGE_DEVICES)` 403). Machine scope only narrows the rows (`visible_rows`), it never refuses.
* Financial year GET: `_readable_space` = the first of MANAGE_MAKERSPACE / MANAGE_MEMBERS / VIEW_FINANCE the actor holds,
  else 403 (PUT is a settings-authority write and stays a named gap).
"""
_DEVICES = (("all", ("manage_devices",)),)
_D = "apps.devices."

ROWS = (
    (_D + "views_adapter_admin", "AdapterListView", "GET", _DEVICES),
    (_D + "views_adapter_admin", "AdapterDetailView", "GET", _DEVICES),
    (_D + "views_adapter_admin", "AdapterCommandListView", "GET", _DEVICES),
    (_D + "views_adapter_admin", "AdapterEventListView", "GET", _DEVICES),
    (_D + "views_adapter_admin_logs", "AdapterAccessDecisionListView", "GET", _DEVICES),
    (_D + "views_adapter_admin_logs", "AdapterUsageListView", "GET", _DEVICES),
    ("apps.admin_api.views_financial_year", "FinancialYearView", "GET",
     (("any", ("manage_makerspace", "manage_members", "view_finance")),)),
)
