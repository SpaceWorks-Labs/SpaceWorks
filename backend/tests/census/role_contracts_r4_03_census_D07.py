"""R4 shard 03: member units, machine-service lifecycle actions, presence settings/guest search.

* member units / unit links: `views_membership_l4_common.staff_space` -> `_makerspace` (visibility, then
  `can(action)` else 403), then the membership.units switch (404).
* machine service actions: `_resolve_request` (visibility, `require_module(machine_service)`, `can(action)` 403).
* presence: `views_staff.staff_space` (`settings=True` -> MANAGE_MAKERSPACE, else MANAGE_MEMBERS): module switch 404
  first, then `require_action` 403.
"""
_VIEW_U = (("all", ("view_member_units",)),)
_MANAGE_U = (("all", ("manage_member_units",)),)
_MEMBERS = (("all", ("manage_members",)),)
_MACHINES = (("all", ("manage_machines",)),)
_SETTINGS = (("all", ("manage_makerspace",)),)
_A = "apps.admin_api."
_P = "apps.presence."

ROWS = (
    (_A + "views_member_units", "MemberUnitListView", "GET", _VIEW_U),
    (_A + "views_member_units", "MemberUnitListView", "POST", _MANAGE_U),
    (_A + "views_member_units", "MemberUnitDetailView", "GET", _VIEW_U),
    (_A + "views_member_units", "MemberUnitDetailView", "PATCH", _MANAGE_U),
    (_A + "views_member_units", "MemberUnitMoveView", "POST", _MANAGE_U),
    (_A + "views_member_units", "MemberUnitArchiveView", "POST", _MANAGE_U),
    (_A + "views_member_units", "MemberUnitRestoreView", "POST", _MANAGE_U),
    (_A + "views_member_units", "MemberUnitLevelsView", "PUT", _MANAGE_U),
    (_A + "views_member_unit_links", "MembershipUnitView", "GET PUT", _MEMBERS),
    (_A + "views_member_unit_links", "StaffUnitScopeView", "GET PUT", _MANAGE_U),
    (_A + "views_member_unit_links", "PlanUnitsView", "PUT", _MANAGE_U),
    (_A + "views_member_unit_links", "MemberImportReviewListView", "GET", _MEMBERS),
    (_A + "views_member_unit_links", "MemberImportReviewApproveView", "POST", _MEMBERS),
    (_A + "views_member_unit_links", "MemberImportReviewRejectView", "POST", _MEMBERS),
    (_A + "views_machine_service_actions", "MachineServiceAcceptView", "POST", _MACHINES),
    (_A + "views_machine_service_actions", "MachineServiceRejectView", "POST", _MACHINES),
    (_A + "views_machine_service_actions", "MachineServiceStartView", "POST", _MACHINES),
    (_A + "views_machine_service_actions", "MachineServiceCompleteView", "POST", _MACHINES),
    (_A + "views_machine_service_actions", "MachineServiceFailView", "POST", _MACHINES),
    (_A + "views_machine_service_actions", "MachineServiceReprintView", "POST", _MACHINES),
    (_A + "views_machine_service_actions", "MachineServiceCloseFailedView", "POST", _MACHINES),  # persona-fx-machines r2 F2
    (_A + "views_machine_service_actions", "MachineServiceCancelView", "POST", _MACHINES),
    (_A + "views_machine_service_actions", "MachineServiceCollectView", "POST", (("all", ("collect_service_request",)),)),
    (_P + "views_anthias", "AnthiasPlayersView", "GET POST", _SETTINGS),
    (_P + "views_anthias", "AnthiasPlayerDetailView", "PATCH DELETE", _SETTINGS),
    (_P + "views_anthias", "AnthiasPlayerTestView", "POST", _SETTINGS),
    (_P + "views_anthias", "AnthiasPlayerSyncView", "POST", _SETTINGS),
    (_P + "views_anthias", "DisplayPlayersView", "PUT", _SETTINGS),
    (_P + "views_display_admin", "DisplayListClaimView", "GET POST", _SETTINGS),
    (_P + "views_display_admin", "DisplayDetailView", "PATCH DELETE", _SETTINGS),
    (_P + "views_display_admin", "DisplayProvisionView", "POST", _SETTINGS),
    (_P + "views_display_admin", "DisplayRotateLinkView", "POST", _SETTINGS),
    (_P + "views_now_config", "StaffNowConfigView", "GET PUT", _SETTINGS),
    (_P + "views_staff_guests", "StaffCheckInGuestSearchView", "GET", _MEMBERS),
)
