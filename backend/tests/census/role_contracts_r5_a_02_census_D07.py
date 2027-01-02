"""R5 lane A shard 02: shelf pointer / shelf checks, booking website, role catalogue read.

* shelf: `services_shelf_pointer.authorize` (module switch 404 first) then `any(can(a) for a in actions)` else 403:
  SHOW_ACTIONS = edit_inventory, issue_request, issue_direct_loan, manage_devices; recording a check uses CHECK_ACTIONS.
* booking website read: `booking_authority.get_space` (resource gate, base manage_bookings) then edit_details/publish_page
  else 403.
* role list: ANY of manage_makerspace / manage_members, else 403 (the local-visibility scope admits standing first).
"""
_SHOW = (("any", ("edit_inventory", "issue_request", "issue_direct_loan", "manage_devices")),)
_CHECK = (("any", ("edit_inventory", "manage_devices")),)
_D = "apps.devices.views_shelf"

ROWS = (
    (_D, "ShelfShowView", "POST", _SHOW),
    (_D, "ShelfClearView", "POST", _SHOW),
    (_D, "ShelfCoverageView", "POST", _SHOW),
    (_D, "ShelfLocationListView", "GET", _SHOW),
    (_D, "ShelfCheckDetailView", "GET", _SHOW),
    (_D, "ShelfCheckListView", "GET", _SHOW),
    (_D, "ShelfCheckListView", "POST", _CHECK),
    ("apps.bookings.views_website_admin", "BookingWebsiteView", "GET", (("grant", ("manage_bookings",)),)),
    ("apps.admin_api.views_roles", "RoleListCreateView", "GET", (("any", ("manage_makerspace", "manage_members")),)),
)
