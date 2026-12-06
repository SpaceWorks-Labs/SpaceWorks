"""FLOW-EVENTS (decisions 1120/1123/1135): the event-family edit routes audited and tested with a real state x edit
x role x tenancy proof. Promoted from the generated seed; every other events key lives in matrix_events*.py."""
from tests.flows.matrix_kit import E

_F = "tests/events/test_flow_audit_events_fevt.py::"
_H = "tests/events/test_flow_audit_events_http_fevt.py::"
_P = "tests/events/test_flow_audit_prize_fevt.py::"
_W = "tests/events/programme/contributions/test_flow_audit_shift_waitlist_fevt.py::"
_A = "tests/events/test_admin_api.py::"
_ROLES = _A + "test_visible_underprivileged_roles_get_403"
_TENANT = _A + "test_invisible_object_scopes_return_404_before_permission"
_HELD = _F + "test_event_capacity_cannot_drop_below_seats_held_by_a_live_checkout"
_CANCELLED = _F + "test_cancelled_event_refuses_every_edit_and_ticket_creation_is_fenced"
_COMPLETED = _F + "test_completed_event_refuses_edits_and_cancel_and_keeps_its_ticket_types"
_TK_ROLES = _H + "test_ticket_detail_edit_role_and_tenancy_matrix"
_TK_SOLD = _H + "test_ticket_detail_edit_is_refused_by_state_once_an_order_line_references_it"
_TK_HELD = _F + "test_ticket_type_held_by_a_pending_order_cannot_be_deleted_or_repriced"
_TK_UNSOLD = _F + "test_unsold_ticket_type_can_be_deleted_and_repriced"
_CL_STATES = _H + "test_checkin_list_edit_by_state_live_archived_restored_and_lowered_allowance"
_CL_ROLES = _H + "test_checkin_list_edit_role_and_tenancy_matrix"

_SR = "tests/flows/test_sweep_events.py::test_roles_sweep_%s[%s]"  # EVT-GAP-A sweep (decisions 1094, 1150)
_ST = "tests/flows/test_sweep_events.py::test_tenancy_sweep_foreign_id_equals_missing_id[%s]"

EDIT_FLOW_MATRIX = {
    ("admin-event-detail", "PATCH"): E(
        "Event",
        states={"draft": [_A + "test_create_is_draft_and_patch_cannot_change_owned_fields"],
                "published": [_HELD, _F + "test_moving_the_event_after_sales_keeps_orders_and_bumps_date_revision",
                              _F + "test_series_capacity_template_cannot_shrink_an_occurrence_below_its_registrations"],
                "cancelled": [_CANCELLED], "completed": [_COMPLETED]},
        roles=[_ROLES], tenancy=[_TENANT]),
    ("admin-event-cancel", "POST"): E(
        "Event",
        states={"published": [_F + "test_cancelling_an_event_voids_pending_orders_and_releases_holds"],
                "cancelled": [_CANCELLED], "completed": [_COMPLETED]},
        roles=[_ROLES], tenancy=[_TENANT]),
    ("admin-event-ticket-detail", "PATCH"): E(
        "TicketType",
        states={"unsold": [_TK_UNSOLD, _F + "test_ticket_sales_window_edit_rejects_inverted_range"],
                "held_by_checkout": [_F + "test_ticket_capacity_cannot_drop_below_seats_held_by_a_live_checkout", _TK_HELD],
                "sold": [_TK_SOLD]},
        roles=[_TK_ROLES], tenancy=[_TK_ROLES]),
    ("admin-event-ticket-detail", "DELETE"): E(
        "TicketType",
        states={"unsold": [_TK_UNSOLD], "held_by_checkout": [_TK_HELD], "sold": [_TK_SOLD]},
        roles=[_TK_ROLES], tenancy=[_TK_ROLES]),
    ("admin-event-series-detail", "PATCH"): E(
        "EventSeries",
        states={"draft": [_F + "test_series_approval_policy_is_not_projected_onto_a_published_occurrence",
                          _F + "test_series_payment_amount_runs_the_single_event_price_hook",
                          _F + "test_series_capacity_raise_promotes_the_waitlist_of_a_published_occurrence",
                          _H + "test_series_capacity_edit_over_http_refuses_below_registrations_with_a_typed_409"]},
        roles=[_H + "test_series_detail_edit_role_and_tenancy_matrix"],
        tenancy=[_H + "test_series_detail_edit_role_and_tenancy_matrix"]),
    ("events-programme-admin-prizes-detail", "PATCH"): E(
        "Prize",
        states={"awarded_published": [_P + "test_award_slots_cannot_drop_below_an_awarded_rank",
                                      _P + "test_prize_track_is_fixed_once_awarded"]}),
    ("events-programme-admin-checkin-list-detail", "PATCH"): E(
        "CheckInList",
        states={"live": [_CL_STATES], "archived": [_CL_STATES]},
        roles=[_CL_ROLES], tenancy=[_CL_ROLES]),
    ("events-programme-admin-shifts-detail", "PATCH"): E(
        "VolunteerShift", roles=[_SR % ("staff_route", "events-programme-admin-shifts-detail-PATCH")], tenancy=[_ST % "events-programme-admin-shifts-detail-PATCH"],
        states={"full_with_waitlist": [_W + "test_raising_capacity_promotes_the_waitlisted_signup",
                                       _W + "test_unlimited_capacity_promotes_and_an_unrelated_edit_does_not"]}),
}


# EVT-GAP-D promotion of the states cells (decisions 1150, 1169, 1172).
from .evt_events_gap_d import apply as _apply_gap_d  # noqa: E402

_apply_gap_d(EDIT_FLOW_MATRIX)


# EVT-ROLES promotion of the roles and tenancy cells (decisions 733, 1150, 1168, 1169).
from .evtr_evidence import apply as _apply_evtr  # noqa: E402

_apply_evtr(EDIT_FLOW_MATRIX)

# EVT-FINISH promotion (decisions 1224, 1228).
from .evtfin_evidence import apply as _apply_evtfin  # noqa: E402

_apply_evtfin(EDIT_FLOW_MATRIX)
