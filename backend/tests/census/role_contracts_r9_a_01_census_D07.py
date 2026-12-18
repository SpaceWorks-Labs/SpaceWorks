"""R9 lane A shard 01 (round 9): rows read from each handler's real authority code (static; apps a-l).

* `QrResolveView.post` -> `boxes.access.scanned_qr_for_action(VIEW_INVENTORY)`. Product fix (593(1)/744, fresh review): a
  scoped miss on a QR that exists now answers staff-with-standing 403 after the qr_management module gate (the helper
  `qr_for_action` / `locked_qr_for_action` already did; the scan helper answered a flat 404).
* claim codes issue / revoke, witnessed waiver: `makerspaces.staff_authority.lock_and_validate_staff_authority` read the
  locked membership only and never asked `rbac.can`, so no gate was recorded. Product change (fresh review): after the
  locked check it now also requires `any(rbac.can(actor, a, space) for a in allowed_actions)` (only ever narrows;
  honours session/device authority limits the locked read cannot see). Actions: claim codes `issue_direct_loan`;
  witnessed waiver any of `manage_members` / `manage_makerspace` / `issue_direct_loan`.
* certification type list: module switch, then `access.can_see_machines` (in-scope MANAGE_MACHINES) -> the `machine` tier,
  exactly like the machine type / machine lists.
* `OrganizationDirectoryView.get`: `_DirectoryView.get` -> `directories.require_event_staff` (a MANAGE_EVENTS scope), the same
  helper as its already-reviewed partner-makerspace sibling.
* `AdminMachineUseOptionsView.get`: machines module (404) then `any(MANAGE_MACHINES, MANAGE_BOOKINGS)` else `deny_local`.
* `MessagingTestView.post`: `settings_space` = the same gate as `MessagingSettingsView` (`manage_makerspace`).
* `ConsumableListView.get`: `_space` is standing (`scope_by_makerspace`) + module; rows are shaped per caller afterwards
  (`rbac.can` inside `_items`, machine and pool scopes) and nothing refuses a role with standing.
* request timeline / inventory chain of custody: `_require_any_audit_scope` (`makerspaces_for_action(VIEW_AUDIT)` empty ->
  403) then the lending-area narrowing of the same VIEW_AUDIT scope.
* `StageResponseFinanceDetailView.get`: `payments.event_payouts.authority.authorize` -> standing (404) then VIEW_FINANCE (403).
* workshop machine links: `authorized_workshop_event` = events + bookings modules, tenant-wide MANAGE_EVENTS AND
  MANAGE_BOOKINGS (each `rbac.can`, `deny_local` for staff), event VIEW; link / unlink add `authorized_machine_booking`
  (booking reservation authority + `can_manage_machine`, the `machine` tier).
"""
_A = "apps."
_ALL = lambda *actions: tuple(("all", (action,)) for action in actions)  # noqa: E731

ROWS = (
    (_A + "boxes.api_views_qr", "QrResolveView", "POST", _ALL("view_inventory")),
    (_A + "admin_api.views_member_claim", "MemberClaimCodeListCreateView", "POST", _ALL("issue_direct_loan")),
    (_A + "admin_api.views_member_claim", "MemberClaimCodeRevokeView", "POST", _ALL("issue_direct_loan")),
    (_A + "admin_api.views_waiver_witness", "AdminWitnessWaiverAcceptanceView", "POST",
     (("any", ("manage_members", "manage_makerspace", "issue_direct_loan")),)),
    (_A + "admin_api.views_certification_types", "CertificationTypeListCreateView", "GET",
     (("machine", ("manage_machines",)),)),
    (_A + "events.views_directories", "OrganizationDirectoryView", "GET", (("filter", ("manage_events",)),)),
    (_A + "events.views_machine_use", "AdminMachineUseOptionsView", "GET",
     (("any", ("manage_machines", "manage_bookings")),)),
    (_A + "integrations.messaging.views_test", "MessagingTestView", "POST", _ALL("manage_makerspace")),
    (_A + "inventory.views_consumables", "ConsumableListView", "GET", (("standing_only", ()),)),
    (_A + "hardware_requests.timeline_views", "RequestTimelineView", "GET", (("filter", ("view_audit",)),)),
    (_A + "hardware_requests.timeline_views", "InventoryChainOfCustodyView", "GET", (("filter", ("view_audit",)),)),
    # 1290 sweep: organizer answer detail independently checks audit access after event authority; backend/apps/events/staged_forms/projections.py:37-42
    (_A + "events.staged_forms.views_admin", "StageResponseDetailView", "GET",
     (("grant", ("manage_events",)), ("all", ("view_audit",)),
      ("refusal_code", ("audit_required", "when:manage_events")))),
    # 1290 sweep: assert the finance refusal for staff with standing; backend/apps/events/staged_forms/views_admin.py:142-147 and backend/apps/payments/event_payouts/authority.py:38-41
    (_A + "events.staged_forms.views_admin", "StageResponseFinanceDetailView", "GET",
     _ALL("view_finance") + (("refusal_code", ("finance_required",)),)),
    (_A + "events.views_machine_booking_links", "EventWorkshopMachinesView", "GET",
     _ALL("manage_events", "manage_bookings")),
    (_A + "events.views_machine_booking_links", "EventWorkshopMachinesView", "POST",
     _ALL("manage_events", "manage_bookings") + (("machine", ("manage_machines",)),)),
    # The replacement authorizes like link / unlink (`authorized_workshop_event`, then `reservation_chain` with
    # `authorized_machine_booking` and `can_manage_machine_space` inside `replace_machine_link`).
    (_A + "events.views_machine_booking_links", "EventWorkshopMachineReplacementView", "POST",
     _ALL("manage_events", "manage_bookings") + (("machine", ("manage_machines",)),)),
    (_A + "events.views_machine_booking_links", "EventWorkshopMachineLinkView", "DELETE",
     _ALL("manage_events", "manage_bookings") + (("machine", ("manage_machines",)),)),
)
