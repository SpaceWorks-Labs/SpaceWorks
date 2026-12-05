"""R6 lane A shard 03: event equipment routes and makerspace hosting invitations.

* Event equipment (`equipment_window.planning_event`, `equipment_desk.staff_desk`, the two pickers): module switches (404)
  first, a cancelled/completed event is a state 404, then `event_authority.can(...)` (a RESOURCE gate: tenant MANAGE_EVENTS
  or a per-event grant; catalogue roles hold no grants, so the base action decides: `grant manage_events`) and, this round,
  `deny_local` so standing without it is 403 (593(1)); it used to answer 404. The desk adds `can(ISSUE_REQUEST)` (also
  `deny_local` now). The loans switch answers before the 403 (673).
* Makerspace hosting invitations: `authority.resolve_makerspace_inviter` = `can(MANAGE_MAKERSPACE)` else 403 (list is derived; create
  and cancel reach it through the workflow). Organisation invitations are organisation-derived.
"""
_G = (("grant", ("manage_events",)),)
_E = "apps.events."

ROWS = (
    (_E + "views_equipment_desk", "EventEquipmentDeskView", "GET", _G + (("all", ("issue_request",)),)),
    (_E + "views_equipment_desk", "EventEquipmentDeskView", "PATCH", _G),
    (_E + "views_equipment_picker", "EventEquipmentProductsView", "GET", _G),
    (_E + "views_equipment_picker", "EventEquipmentKitsView", "GET", _G),
    (_E + "views_equipment_window", "EventEquipmentAvailabilityView", "GET", _G),
    (_E + "views_equipment_window", "EventEquipmentPlanView", "POST", _G),
    ("apps.hosting_requests.views_staff", "MakerspaceHostingInvitationsView", "POST",
     (("all", ("manage_makerspace",)),)),
    ("apps.hosting_requests.views_staff", "MakerspaceHostingInvitationCancelView", "POST",
     (("all", ("manage_makerspace",)),)),
)
