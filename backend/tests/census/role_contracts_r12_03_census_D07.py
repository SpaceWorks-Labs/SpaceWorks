"""R12 shard 03 (D07-CLASSIFY, chunk 3: maintenance, makerspaces, notifications, operations): rows read from source.

Each row below was read from the handler and the helper it calls; nothing is inferred from a path.

* `maintenance/repairs/views_staff.IssuePhotoUploadView.post`: `require_issues` (module 404), then `works_here` =
  `areas.manages_any` (can manage_machines / edit_inventory / manage_bookings) or `can(work_repairs)`; else 403.
  The Space Manager passes on the first `can(manage_machines)`, so the row is an `any` over the four actions.
* `ServiceStateView.get`: `can(set_service_state)` or `areas.manager_may(..., "machine")` (= `can(manage_machines)`),
  else 403 before the module gate. A Technician with no coverage passes the gate and receives an empty list.
* `RoomOutageListView.get` (views_maintenance): `manager_may(bookable_space)` (= `can(manage_bookings)`) or
  `can(set_service_state)`, else 403 after the rooms switch.
* `RoomOutageImpactView.get`: the room is looked up, then `service_state._gate` -> `authority.may_act_on_subject` =
  `manager_may` (`can(manage_bookings)`) or a Technician who COVERS that room. The census Technician has no room
  coverage, so only `manage_bookings` admits and a standing role without it gets `errors.out_of_scope` (403).
* `LoanRepairsView` GET/POST: `loan_handoff.require_manager` = `is_manager` (`can(edit_inventory)`) or
  `can(accept_request)` (decision 221c), else `out_of_scope` 403 after the repairs switch.
* `IssueListView.get`, `SubjectScheduleListView.get`: the actor's space comes from `rbac.scope_by_makerspace`
  (standing) and the rows are narrowed by `can()` per area; no action refuses. Staff with standing and no area
  authority get an empty 200 (INVARIANTS, area-scoped lists), so the row is `standing_only`.
* `MaintenanceFeedView` GET/POST/DELETE: `calendar_feed.feed_space` requires a machine in the actor's machine scope
  (`scope_machines_for_actor` -> `makerspaces_for_action(manage_machines)`), else 403; row is `filter manage_machines`.
* `makerspaces/membership_freeze_views.StaffPauseView.post`: `staff_membership(..., "freeze")` scopes the row with
  `scope_by_action(manage_members)`; a hidden row is refused 403 (`deny_local`) for staff. Same row as its derived DELETE.
* `settings_authority_views.EffectiveSettingsAuthorityView.get`: `visible_modules` = Space Manager (`can(manage_makerspace)`)
  or `can` of any module-manager action (events, bookings, machines, inventory, shop); none -> 403.
* `showcase_views_space` Admin{Skill,Project}ListView GET, AdminHideListView POST, AdminHideDetailView GET/DELETE: `_space` =
  `staff_space(..., "showcase", MANAGE)` = `_makerspace(actor, id, manage_members)` (a recorded `can(manage_members)`).
"""
_MACHINE_ISSUE_ANY = ("manage_machines", "edit_inventory", "manage_bookings", "work_repairs")
_MODULE_MANAGERS = ("manage_makerspace", "manage_events", "manage_bookings", "manage_machines", "edit_inventory",
                    "manage_shop")
_SHOWCASE = (("all", ("manage_members",)),)
_M = "apps.makerspaces.showcase_views_space"

ROWS = (
    ("apps.maintenance.repairs.views_staff", "IssuePhotoUploadView", "POST", (("any", _MACHINE_ISSUE_ANY),)),
    ("apps.maintenance.repairs.views_staff", "ServiceStateView", "GET",
     (("any", ("set_service_state", "manage_machines")),)),
    ("apps.maintenance.repairs.views_maintenance", "RoomOutageListView", "GET",
     (("any", ("manage_bookings", "set_service_state")),)),
    ("apps.maintenance.repairs.views_outage_impact", "RoomOutageImpactView", "GET", (("all", ("manage_bookings",)),)),
    # 1290 sweep: assert the typed loan repairs refusal for staff with standing; backend/apps/maintenance/repairs/loan_handoff.py:34-38 and backend/apps/maintenance/repairs/errors.py:22-23
    ("apps.maintenance.repairs.views_loan_handoff", "LoanRepairsView", "GET POST",
     (("any", ("edit_inventory", "accept_request")), ("refusal_code", ("out_of_scope",)))),
    ("apps.maintenance.repairs.views_issues", "IssueListView", "GET", (("standing_only", ()),)),
    ("apps.maintenance.repairs.views_maintenance", "SubjectScheduleListView", "GET", (("standing_only", ()),)),
    ("apps.maintenance.views_feed", "MaintenanceFeedView", "GET POST DELETE", (("filter", ("manage_machines",)),)),
    ("apps.makerspaces.membership_freeze_views", "StaffPauseView", "POST", (("filter", ("manage_members",)),)),
    ("apps.makerspaces.settings_authority_views", "EffectiveSettingsAuthorityView", "GET", (("any", _MODULE_MANAGERS),)),
    (_M, "AdminSkillListView", "GET", _SHOWCASE),
    (_M, "AdminProjectListView", "GET", _SHOWCASE),
    (_M, "AdminHideListView", "POST", _SHOWCASE),
    (_M, "AdminHideDetailView", "GET DELETE", _SHOWCASE),
)
