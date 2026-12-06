"""R8 lane A shard 01 (round 8): rows read from each handler's real authority code.

* analytics (`analytics/api.py` + `analytics/access.py`): `viewer_scope` = `rbac.can(VIEW_ANALYTICS)` (after the standing
  / module guard) for the summary, the embed URL and the telemetry read; `manager_scope` = this space's Space Manager
  identity (`rbac.is_space_manager_identity`) for the connection, the database login (create / revoke / rotate) and the
  telemetry write. Roles with standing but without the authority answer 403 `permission_denied`.
* `MakerspaceKeyEventsView.get`: standing check, then `rbac.can(MANAGE_MAKERSPACE)` -> 403, then a scoped list.
* `MemberRegisterBulkView.post` / `JoinRequestBulkDecideView.post`: `staff_space(...)` -> `_makerspace(actor, id, MANAGE_MEMBERS)`.
* `StaffSearchView.get`: `visible_space` is standing only; each entity list then SHAPES the result by the caller's own
  actions ("Disabled or unauthorized entity lists contribute no hits"), so nothing refuses a role with standing.
* `MemberActivityView.get`: ANY area action (decision 248), with handover-only desks refused by `deny_local`.
* bookings: `get_space(...)` / `booking_authority.can(...)` are the grant clause (MANAGE_BOOKINGS tenant authority or a
  space grant); the queue and issue list scope spaces through `spaces_for` (a MANAGE_BOOKINGS FILTER whose empty result
  is refused 403 by `_reservation_spaces`); issue resolve is the same FILTER (product fix below).
Product fixes (fresh review): `BookingIssueResolveView.post` answered a flat 404 to staff with standing but no
reservation authority -> `deny_local` (593(1)/733); `BookingEquipmentProductsView.get` likewise (its twin Kits view already
did this, module 404 first per 673).
"""
_ANALYTICS = "apps.analytics."
_AREAS = ("manage_members", "manage_events", "manage_bookings", "manage_machines", "manage_shop", "view_shop",
          "view_inventory", "accept_request", "work_repairs", "run_maintenance", "set_service_state", "view_finance",
          "record_payment")
_VIEW = (("all", ("view_analytics",)),)
_MANAGER = (("identity", ()),)
_GRANT = (("grant", ("manage_bookings",)),)

ROWS = (
    (_ANALYTICS + "api", "AnalyticsSummaryView", "GET", _VIEW),
    (_ANALYTICS + "api", "AnalyticsEmbedView", "GET", _VIEW),
    (_ANALYTICS + "api", "AnalyticsConnectionView", "GET PATCH", _MANAGER),
    (_ANALYTICS + "api", "AnalyticsLoginView", "POST DELETE", _MANAGER),
    (_ANALYTICS + "api", "AnalyticsLoginRotateView", "POST", _MANAGER),
    (_ANALYTICS + "telemetry_api", "TelemetryView", "GET", _VIEW),
    (_ANALYTICS + "telemetry_api", "TelemetryView", "PATCH", _MANAGER),
    ("apps.encryption.key_events", "MakerspaceKeyEventsView", "GET", (("all", ("manage_makerspace",)),)),
    ("apps.admin_api.views_member_register_bulk", "MemberRegisterBulkView", "POST", (("all", ("manage_members",)),)),
    ("apps.admin_api.views_membership_desk", "JoinRequestBulkDecideView", "POST", (("all", ("manage_members",)),)),
    ("apps.admin_api.search", "StaffSearchView", "GET", (("standing_only", ()),)),
    # 1290 sweep: pin the documented handover-only exclusion and retain the area-action check; backend/apps/admin_api/views_member_activity.py:68-81,87-100
    ("apps.admin_api.views_member_activity", "MemberActivityView", "GET",
     (("any_except", (*_AREAS, "refuse_handout_only")),)),
    ("apps.bookings.views_arrival", "BookingArrivalReverseView", "POST", _GRANT),
    ("apps.bookings.views_admin_booking_readiness", "StaffBookingReadinessView", "GET", _GRANT),
    ("apps.bookings.views_admin_booking_readiness", "BookingReadinessView", "GET",
     (("filter", ("manage_bookings",)), ("grant", ("manage_bookings",)))),
    ("apps.bookings.views_equipment_picker", "BookingEquipmentProductsView", "GET", _GRANT),
    ("apps.bookings.views_equipment_picker", "BookingEquipmentKitsView", "GET", _GRANT),
    ("apps.bookings.views_queue", "BookingQueueView", "GET", (("filter", ("manage_bookings",)),)),
    ("apps.bookings.views_queue", "BookingIssueListView", "GET", (("filter", ("manage_bookings",)),)),
    ("apps.bookings.views_queue", "BookingIssueResolveView", "POST", (("filter", ("manage_bookings",)),)),
)
