"""R13 shard 02 (D07-HARNESS): per-route rows for views mounted under several URL names (decision 1064).

The public page editor and its assets are one class mounted twice (`makerspaces/public_page_editor_urls.py::patterns`). The makerspace mount's authority is
`public_page_authority.lock_local_manager` / `read_local_manager`: `reject_platform(tenant=True)`, other-space staff are
absent (404), then `_require_local_manager`: an ACTIVE membership whose assigned role is the space's `space_manager` role
AND `rbac.can(MANAGE_MAKERSPACE)`. The only catalogue role holding manage_makerspace is the Space Manager, so the recorded
`can` is the clause (the platform superadmin edits like the Space Manager and is outside the catalogue roles).

The `organization-public-page-*` mounts are organization-derived (`lock_organization_governor`: an OrganizationMembership
with manage_organization_profile) and are classified by the organization matrix (`org_contracts_r13_census_D07`), not here.
"""
ROWS = ()
EDITOR = (
    ("PageEditorView", "GET PUT", "editor"), ("PagePublishView", "POST", "publish"),
    ("PageUnpublishView", "POST", "unpublish"), ("PageHandleView", "PUT DELETE", "handle"),
    ("PageHandleAvailabilityView", "GET", "handle-availability"), ("PagePreviewView", "POST", "preview"),
    ("PageRevisionsView", "GET", "revisions"),
)
ASSET = (("PageAssetsView", "POST", "assets"), ("PageAssetDetailView", "GET DELETE", "asset"))
LOCAL_MANAGER = (("all", ("manage_makerspace",)),)
ROUTE_ROWS = tuple(
    ("apps.makerspaces." + module, cls, methods, "makerspace-public-page-" + suffix, LOCAL_MANAGER)
    for module, group in (("public_page_editor_views", EDITOR), ("public_page_asset_views", ASSET))
    for cls, methods, suffix in group)

# `AnalyticsView` serves many report keys, one URL name each (`operations/urls.py` passes `{"report_key": ...}`): inventory-first
# resolution (`_makerspace_for_report_view`: view_inventory scope UNION the report's own action scope, a handout-only role
# refused), then `require_report_action` = can(ANY of the report's `definition_actions`). The action tuple of each key is read
# from `REPORT_REGISTRY` and pinned by `test_kinds_r13_census_D07.test_analytics_rows_equal_the_registry_actions`.
# 1290 sweep: the generic fixture selects evidence-compliance while the export still selects taken-items, both requiring VIEW_AUDIT; backend/apps/operations/urls.py:90-107 and report_definitions_coverage.py:22-26
ANALYTICS_KEYS = {
    "active-loans": ("view_audit",), "booking-utilization": ("manage_bookings",), "damaged-lost": ("view_inventory",),
    "damaged-missing": ("view_audit",), "event-attendance": ("manage_events",), "fablab-health": ("manage_machines",),
    "machine-usage": ("manage_machines",), "maintenance-activity": ("manage_machines", "run_maintenance"),
    "member-activity": ("manage_members",), "most-lent": ("view_inventory",), "payment-reconciliation": ("view_finance",),
    "qr-scans": ("view_inventory",), "recently-added": ("view_audit",), "returns": ("view_audit",),
    "summary": ("view_inventory",), "taken-items": ("view_audit",), "top-borrowers": ("view_audit",),
}
# 1290 sweep: record the desk-only refusal even when the role holds view_inventory; backend/apps/operations/views_report_helpers.py:63-73,133-136
INVENTORY_ANALYTICS = frozenset({"damaged-lost", "most-lent", "qr-scans", "summary"})
REPORT = tuple(
    ("analytics-" + key, "AnalyticsView", "GET",
     (("any_except", (*actions, "refuse_handout_only")),) if key in INVENTORY_ANALYTICS else (("any", actions),))
    for key, actions in ANALYTICS_KEYS.items()
)
REPORT += (("analytics-generic", "AnalyticsView", "GET", (("any", ANALYTICS_KEYS["taken-items"]),)),
           ("report-export", "ReportExportView", "GET", (("any", ANALYTICS_KEYS["taken-items"]),)))
ROUTE_ROWS += tuple(("apps.operations.views_reports", cls, methods, name, clauses) for name, cls, methods, clauses in REPORT)
