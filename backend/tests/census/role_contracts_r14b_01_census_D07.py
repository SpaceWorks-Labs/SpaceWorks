"""R14 lane B shard 01 (D07 area lane B, decision 1066): maintenance, repairs and incidents, read from each handler.

The census subject is an INVENTORY ITEM (repairs, schedules, work orders), a ROOM (service state) and an `other`-area incident
(`adapters/d07_subject_builders_r14b.py`), so the area manager a row names is the one that subject selects; a role that
manages another area is refused, and the row says so.

* repair step routes (`repairs/views_issues.py`, 13 `_StepView` classes + IssueDetail): `views_common.issue_for` =
  `rbac.scope_by_makerspace` (no standing: 404) then `authority.visible_issues` (an item issue is visible to `can(edit_inventory)`
  while the inventory repairs switch is on, a Technician only on a job assigned to them), else `deny_local` (593: 403 for staff
  standing, the module 404 first). Each service then re-checks: `_require_manager` / `_require_worker` = `manager_may` = `can(edit_inventory)`
  for an item; payout adds `finance_view.may_record("inventory")`, which `edit_inventory` (DOMAIN_ACTIONS) already grants.
* `IssueListView.post`: `open_issue` -> `manager_may` else `errors.out_of_scope` (403), after the repairs switch.
* `ServiceStateView.post`: `service_state._gate` -> `authority.may_act_on_subject`; a ROOM subject is `manager_may` = `can(manage_bookings)`
  (a Technician with no coverage row is refused), else `errors.out_of_scope` (403).
* `SubjectScheduleListView.post` / `SubjectScheduleDetailView.patch` / `SubjectScheduleRunView.post`: `maintenance_subjects` writers:
  `manager_may` (item -> `can(edit_inventory)`); run also admits a covering Technician (none in the census world). `_schedule` is
  `scope_by_makerspace` only, so no standing is 404.
* `views_work_orders.WorkOrderListView.post` / `WorkOrderMoveView` / `WorkOrderAssignView`: `work_orders.may_manage` -> item
  `can(edit_inventory)`; move/assign look the row up through `_order` (`visible()` then `deny_local`, 593).
* incidents (`incidents/views.py`, `views_assignees.py`): `scope.can_triage` / `can_read` -> `visible_incidents`: the Space Manager
  (`can(manage_makerspace)`) reads everything, an area manager only their area, `other` is the Space Manager's alone. The row is the
  `other`-area incident, so only `manage_makerspace` passes. PRODUCT DEFECT (593): `_staff_incident` answers a flat `NotFound`
  (404) to every staff role with standing but no reach, including roles holding NO incident-area action, where decision 1069 wants
  403 for a role without a base action (404 only for a role holding one). Rows use `area_object` (lane A's kind).
"""
_ITEM = (("all", ("edit_inventory",)),)
# Decision 1069 / 230(d): a role holding a base area action but not this item's area gets 404; no base action is 403.
_REPAIR_BASE = ("manage_machines", "edit_inventory", "manage_bookings", "work_repairs")
_ITEM_OBJECT = (("area_object", tuple("base:" + a for a in _REPAIR_BASE) + ("area:edit_inventory",)),)
_INCIDENT_BASE = ("manage_makerspace", "edit_inventory", "accept_request", "reject_request", "manage_qr", "manage_machines",
                  "manage_printing", "manage_events", "manage_bookings")
_INCIDENT_OBJECT = (("area_object", tuple("base:" + a for a in _INCIDENT_BASE) + ("area:manage_makerspace",)),)
_ROOM = (("all", ("manage_bookings",)),)
# `errors.out_of_scope` is a typed 403 (code `out_of_scope`, not `permission_denied`): `refusal_code` (lane C) carries it.
_ROOM_TYPED = _ROOM + (("refusal_code", ("out_of_scope",)),)
_ITEM_TYPED = _ITEM + (("refusal_code", ("out_of_scope",)),)
_SPACE_MANAGER = (("all", ("manage_makerspace",)),)
_V = "apps.maintenance.repairs.views_issues"
_STEPS = ("IssueTriageView", "IssueRejectView", "IssueAssignView", "IssueUnassignView", "IssueDispatchView", "IssueStartView",
          "IssueWorkLogView", "IssuePartsView", "IssueQuoteView", "IssueApproveView", "IssuePayoutView", "IssueFixView",
          "IssueCloseView")
_I = "apps.maintenance.incidents.views"

ROWS = (
    (_V, "IssueListView", "POST", _ITEM_TYPED),
    (_V, "IssueDetailView", "GET", _ITEM_OBJECT),
    *((_V, name, "POST", _ITEM_OBJECT) for name in _STEPS),
    ("apps.maintenance.repairs.views_staff", "ServiceStateView", "POST", _ROOM_TYPED),
    ("apps.maintenance.repairs.views_maintenance", "SubjectScheduleListView", "POST", _ITEM),
    ("apps.maintenance.repairs.views_maintenance", "SubjectScheduleDetailView", "PATCH", _ITEM),
    ("apps.maintenance.repairs.views_maintenance", "SubjectScheduleRunView", "POST", _ITEM),
    ("apps.maintenance.views_work_orders", "WorkOrderListView", "POST", _ITEM),
    ("apps.maintenance.views_work_orders", "WorkOrderMoveView", "POST", _ITEM_OBJECT),
    ("apps.maintenance.views_work_orders", "WorkOrderAssignView", "POST", _ITEM_OBJECT),
    (_I, "IncidentDetailView", "GET PATCH", _INCIDENT_OBJECT),
    (_I, "IncidentActionListView", "POST", _INCIDENT_OBJECT),
    (_I, "IncidentActionDetailView", "PATCH", _INCIDENT_OBJECT),
    ("apps.maintenance.incidents.views_assignees", "IncidentAssigneeListView", "GET", _INCIDENT_OBJECT),
)
