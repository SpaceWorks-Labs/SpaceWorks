"""R9 lane B shard 01 (apps m-z): rows read from each handler's real authority code (CENSUS-D07-CLOSE, round 9).

* `operations/related_facts` (event + booking related facts GET): subject authority is the event/booking authority, whose
  tenant-wide arm is `can(MANAGE_EVENTS)` / `can(MANAGE_BOOKINGS)` (a resource grant is the other arm, hence `grant`).
  Product fix (593(1)/733): `_require_or_404` answered a flat 404 to STAFF with standing but no authority; it is now
  `deny_local` (403 for staff standing, the plain 404 for a member, a grant-only holder or a stranger).
* `managed_hosting/views_allowances.StaffAllowancesView.get`: truthiness of `effective_actions` only (standing).
* `managed_hosting/views_space.SpaceInvoiceListView.patch`: `_space` = standing, then `can(MANAGE_MAKERSPACE)` else 403.
* `makerspaces/public_stats_settings_views.PublicStatsSettingsView.get`: `scope_by_visibility_or_action` (resolve_scope =
  standing); the reads shape the payload and never refuse.
* `maintenance/incidents/views.IncidentListView`: `scope.is_staff_reader` / `can_record` = Space Manager or any action that
  opens a READER_AREAS area (lending, machines, events, bookings). A Technician only reads through contact coverage,
  which the census world does not grant, so Technician is refused on both verbs.
"""
_INCIDENT_AREAS = ("manage_makerspace", "edit_inventory", "accept_request", "reject_request", "manage_qr",
                   "manage_machines", "manage_printing", "manage_events", "manage_bookings")

ROWS = (
    ("apps.operations.views_related_facts", "EventRelatedFactsView", "GET", (("grant", ("manage_events",)),)),
    ("apps.operations.views_related_facts", "BookingRelatedFactsView", "GET", (("grant", ("manage_bookings",)),)),
    ("apps.managed_hosting.views_allowances", "StaffAllowancesView", "GET", (("standing_only", ()),)),
    ("apps.managed_hosting.views_space", "SpaceInvoiceListView", "PATCH", (("all", ("manage_makerspace",)),)),
    ("apps.makerspaces.public_stats_settings_views", "PublicStatsSettingsView", "GET", (("standing_only", ()),)),
    ("apps.maintenance.incidents.views", "IncidentListView", "GET POST", (("any", _INCIDENT_AREAS),)),
)
