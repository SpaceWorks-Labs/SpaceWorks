"""R14 lane B shard 02 (D07 area lane B, decision 1066): hardware_requests and bookings, read from each handler.

* kiosk replay recovery (`hardware_requests/replay_recovery_*`): the list asks `any(can(action))` over the five handover operation
  actions (assign_box, issue_request, return_request, issue_direct_loan) and `deny_local` (593: 403) otherwise; detail and resolve
  look the failed row up through `visible_replays` (one action-scope lookup per kind) and `deny_local` for a hidden row; resolve then
  `require_action(OPERATION_ACTIONS[kind])`. The census replay is an `assign_box` failure.
* `kit_views.StaffKitPreviewView.post`: `gate_local_action` over the action the BODY selects (issue without a request id =
  issue_direct_loan), module `request_workflow` first (593/448).
* `contextual_equipment_views.ContextualStaffView.post`: no gate in the view; `contextual_equipment_service.create_pending` ->
  `bridge.preauthorize_staff`: for a booking source `booking_authority.can(MANAGE_RESERVATIONS)` (tenant `manage_bookings` or a
  resource grant, hence `grant`), every refusal an `Http404`. PRODUCT DEFECT (593): standing without the action is 404, not 403.
* booking context (`bookings/views_loan_context.py`, `loan_context_services.py`): `require_request_actor` = module `bookings` then
  the source action (`accept_request` for a reviewed request, `issue_direct_loan` for an admin direct loan) with `deny_local` (403);
  a read with no linked booking then needs `can(manage_bookings)` and answers `NotFound` otherwise; PUT/DELETE re-check
  `booking_authority.can(MANAGE_RESERVATIONS)` / `can(manage_bookings)` and answer `NotFound`: a role holding the
  source action but not `manage_bookings` is 404, which decision 1069 / 230(d) allows (`gated_reach`: 403 without the source action,
  404 without the booking reach), so it is NOT a defect. One class, two URL names, so these are per-route rows.
"""
_REPLAY_ACTIONS = ("assign_box", "issue_request", "return_request", "issue_direct_loan")
_R = "apps.hardware_requests.replay_recovery_views"
_CTX = "apps.bookings.views_loan_context"
_REQUEST = (("gated_reach", ("base:accept_request", "area:manage_bookings")),)
_LOAN = (("gated_reach", ("base:issue_direct_loan", "area:manage_bookings")),)
_REQUEST_GET = _REQUEST_PUT = _REQUEST
_LOAN_GET = _LOAN_PUT = _LOAN

ROWS = (
    (_R, "ReplayRecoveryListView", "GET", (("any", _REPLAY_ACTIONS),)),
    (_R, "ReplayRecoveryDetailView", "GET", (("filter", ("assign_box",)),)),
    (_R, "ReplayRecoveryResolveView", "POST", (("filter", ("assign_box",)), ("all", ("assign_box",)))),
    ("apps.hardware_requests.kit_views", "StaffKitPreviewView", "POST", (("all", ("issue_direct_loan",)),)),
    ("apps.hardware_requests.contextual_equipment_views", "ContextualStaffView", "POST", (("grant", ("manage_bookings",)),)),
)
ROUTE_ROWS = (
    (_CTX, "BookingLoanContextView", "GET DELETE", "admin-request-booking-context", _REQUEST_GET),
    (_CTX, "BookingLoanContextView", "PUT", "admin-request-booking-context", _REQUEST_PUT),
    (_CTX, "BookingLoanContextView", "GET DELETE", "admin-direct-loan-booking-context", _LOAN_GET),
    (_CTX, "BookingLoanContextView", "PUT", "admin-direct-loan-booking-context", _LOAN_PUT),
)
