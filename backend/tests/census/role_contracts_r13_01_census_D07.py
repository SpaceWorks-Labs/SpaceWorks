"""R13 shard 01 (D07-HARNESS): the handout-excluded any-of rows (`any_except`), each read from its handler.

* `AccountabilityReportView.get` (`operations/accountability_access.py`): `can(MANAGE_MEMBERS)` reads everything, else the
  inventory reader (`view_inventory`) reads the overdue/repeat-damage rows; both resolve through `refuse_handout_only`
  (`views_report_helpers.py`), so the Handover desk is 403 although it holds view_inventory.
* Notification List / UnreadCount / MarkRead / MarkAllRead (`notifications/views.py::_makerspace_for_manager`): module gate,
  then `is_handout_only` (403), then `role_scope.is_machine_only` (403: the feed has no machine provenance), then
  `can(view_inventory) or can(manage_printing) or can(manage_makerspace)`. MANAGE_MACHINES implies manage_printing, so the
  machine-only exclusion is what refuses the scoped Machine Manager.
* `ReportCatalogView.get` (`views_report_helpers._makerspace_for_catalog`): the union of every non-platform report's
  `definition_actions`, then `refuse_handout_only`. The union is pinned by `test_kinds_r13_census_D07.py`.
* `AreaOverviewView.get`: a counter role is answered 404 first (224(d)); the census factory binds `section=finance`, whose gate
  is `finance_view(...).any` = view_finance or one of the DOMAIN_ACTIONS actions (`finance_space`, `deny_local` otherwise).
  The other sections (tobuy/consumables/repairs/warranties) share the URL name, so they are not separate rows: an area lane
  that needs them adds a section-keyed builder (see docs in `d07_subject_builders_r13`).
"""
from tests.census.adapters.d07_kinds_r13 import ANY_EXCEPT

REPORT_ACTIONS = (
    "accept_request", "edit_inventory", "manage_bookings", "manage_devices", "manage_donations", "manage_events",
    "manage_machines", "manage_makerspace", "manage_member_cards", "manage_members", "manage_printing", "manage_qr",
    "manage_shop", "reject_request", "run_maintenance", "scan_member_cards", "set_service_state", "view_analytics",
    "view_audit", "view_finance", "view_inventory", "work_repairs")
FINANCE_AREA_ACTIONS = ("view_finance", "edit_inventory", "manage_machines", "manage_bookings", "manage_events",
                        "manage_shop", "manage_donations")
NOTIFICATION = ((ANY_EXCEPT, ("view_inventory", "manage_printing", "manage_makerspace",
                              "refuse_handout_only", "refuse_machine_only")),)

ROWS = (
    ("apps.operations.views_reports", "AccountabilityReportView", "GET", (
        (ANY_EXCEPT, ("manage_members", "view_inventory", "refuse_handout_only")),)),
    ("apps.notifications.views", "NotificationListView", "GET", NOTIFICATION),
    ("apps.notifications.views", "NotificationUnreadCountView", "GET", NOTIFICATION),
    ("apps.notifications.views", "NotificationMarkReadView", "POST", NOTIFICATION),
    ("apps.notifications.views", "NotificationMarkAllReadView", "POST", NOTIFICATION),
    ("apps.operations.views_reports", "ReportCatalogView", "GET", (
        (ANY_EXCEPT, (*REPORT_ACTIONS, "refuse_handout_only")),)),
    ("apps.operations.views_area_overview", "AreaOverviewView", "GET", (
        (ANY_EXCEPT, (*FINANCE_AREA_ACTIONS, "hide_handout_only")),)),
)
