"""R6 lane B shard 01: operations dashboard (ANY-of area gate read from the handler).

`DashboardView.get`: a handout-only caller returns the queue-only dashboard before the gate; everyone else needs ANY of the
ten actions below (VIEW_INVENTORY ... WORK_REPAIRS, decision 242(i)) or gets PermissionDenied (403, standing proven by
`scope_by_makerspace` on the servable queryset first; no standing = 404).
"""
ROWS = (
    ("apps.operations.views_dashboard_api", "DashboardView", "GET", (("any", (
        "view_inventory", "manage_printing", "manage_makerspace", "manage_events", "manage_bookings",
        "manage_members", "manage_machines", "view_finance", "manage_shop", "work_repairs")),)),
)
