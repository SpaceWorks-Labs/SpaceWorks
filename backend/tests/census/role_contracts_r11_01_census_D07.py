"""R11 shard 01 (D07 closer, round 11): security verdicts for the 15 "Handler omitted reviewed authority checks" cases.

* `users/{booking,event,machine,inventory}-managers` + `users/handover` GET (`StaffListCreateView`): the handler asks
  `manage_staff` (superadmin only, ALL) and, for every other actor, `manage_makerspace` (a scope filter, delegable roles).
  The derived row `filter manage_staff` could never be the Space Manager's gate. Row is now `filter manage_makerspace`;
  PRODUCT fix: standing staff with no `manage_makerspace` anywhere used to get 200 [] and now get 403 (593(1)/(2)).
* Deposit settle / prize verify / forfeit / fulfil / recovery resolve (`events.judging`): the gate is
  `payouts.may_record` = `can(RECORD_PAYMENT) or can(MANAGE_EVENTS)` (finance authority or the Event Manager; the
  handler docstrings say so). The derived `grant manage_events` row was one half of an ANY; the Space Manager passes on
  `record_payment` first. Row is `any(record_payment, manage_events)`. No handler change: both actions are checked, 403 after
  the events switch (`deny_local`), 404 without standing.
* `PendingRequestsView.get` / `RejectRequestView.post`: authority is a scoped lookup (`scope_by_action`) behind the
  `CanReviewRequest` permission (ANY of accept/reject), never a `can()`. Rows in r3 are `filter accept_request` /
  `filter reject_request` now. No fixed role holds only one of the two actions, so the matrix cannot see the residual
  edge (an accept-only/reject-only custom role gets 404 on the other surface) - reported, not changed.
* `MakerspaceWarrantyReportView.get` (row in r3): `can(EDIT_INVENTORY) or machine_access.can_see_machines`; the machine half is
  `manage_machines`, so the row is `any(edit_inventory, manage_machines)` (a Machine Manager reads the machine warranties).
* PICKERS - `AccessibleSpaceListView`, `AccessibleEventListView`, `EventHostOptionsView`, `OrganizedEventAttendanceView`: each
  lists only the rows the caller has authority over THROUGH A PER-RESOURCE GRANT as well as the tenant action
  (`booking_authority.spaces_for`, `event_authority.events_for/organized_events_for`, `host_makerspaces`), so a staff member with
  standing and no grant correctly sees an empty page; a 403 would break the picker for every grant holder who is not a tenant
  manager. The base gate is standing (`IsActiveStaff`), so the rows are `standing_only`, not `filter manage_X` (593(2) licenses an
  empty list only behind an independent base gate). No data beyond the caller's own authority leaves.
* `EventRegistrationQueueView.get`, `event_reimbursements` admin views (via `http.admin_event`), `InvitationRequestDecline/Invite`,
  `MembershipTermCancel`: rows unchanged; PRODUCT fixes make the handlers match them (standing without the action is 403 after
  the module switch, not the 404 a missing/foreign id gets).
"""
_BOOK = (("standing_only", ("manage_bookings",)),)  # the action is the tenant half of the grant union (documentation:
_EVENTS = (("standing_only", ("manage_events",)),)  # standing_only ignores it; the deriver cross-check needs the overlap)
_RECORD = (("any", ("record_payment", "manage_events")),)
_P = "apps.events.judging."

ROWS = (
    ("apps.admin_api.views_users", "StaffListCreateView", "GET", (("filter", ("manage_makerspace",)),)),
    ("apps.bookings.views_accessible_spaces", "AccessibleSpaceListView", "GET", _BOOK),
    ("apps.events.views_accessible_events", "AccessibleEventListView", "GET", _EVENTS),
    ("apps.events.views_event_surface_settings", "EventHostOptionsView", "GET", _EVENTS),
    ("apps.events.views_admin_organized_attendance", "OrganizedEventAttendanceView", "GET", _EVENTS),
    (_P + "views_money", "DepositSettle", "POST", _RECORD),
    (_P + "views_prize", "PrizeClaimVerify", "POST", _RECORD),
    (_P + "views_prize", "PrizeForfeit", "POST", _RECORD),
    (_P + "views_prize", "PrizeFulfil", "POST", _RECORD),
    (_P + "views_prize", "PrizeRecoveryResolve", "POST", _RECORD),
    # 1273 lane 5 (shard 21): the same may_record gate (payouts.may_record via require_recorder / event_for_money) guards the
    # prize-money mutations below; the Space Manager passes on record_payment first, so `grant manage_events` was never recorded.
    # 1273 lane 5 (decision 1524 ruling): the machine gate is the machine-scope authority by design (INVARIANTS "Machine scoping"): `_space` asks
    # rbac.can(MANAGE_MACHINES) and the machine/pool/request lookups narrow through role_scope, which records no `filter` row.
    ("apps.admin_api.views_machine_service_printer", "MachineServiceTypedManualUsageView", "POST", (("all", ("manage_machines",)),)),
    (_P + "views_l21b", "PrizePayouts", "POST", _RECORD),
    (_P + "views_l21b", "PrizePayoutReverse", "POST", _RECORD),
    (_P + "views_prize", "AdminPrizeSplit", "POST", _RECORD),
    (_P + "views_prize", "PrizeClaimReveal", "POST", _RECORD),
    (_P + "views_peoples_choice", "PeoplesChoicePayouts", "POST", _RECORD),
)
