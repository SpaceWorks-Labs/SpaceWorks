"""FLOW-MACH (decisions 1123/1124/1131/1136): the machine, booking-space, work-order and warranty routes this lane proved.

States come from ``states.py`` (Machine, BookableSpace, Warranty hand-listed; WorkOrder derived). The proofs drive the
service the route calls (see handover/reports/FLOW-AUDIT-1.0.0-MACH.md). Role and tenancy nodes cite existing suites.
"""
from __future__ import annotations

from .matrix_kit import E

_F = "tests/machines/test_flow_audit_mach.py::"
_G = "tests/machines/test_flow_audit_mach_1136.py::"
_M = "tests/test_machines.py::"
_B = "tests/bookings/test_services.py::"
_BK = "tests/bookings/test_resource_authority.py::"
_W = "tests/test_warranty.py::"
_SWEEP = "tests/machines/test_machine_role_surface_sweep.py::test_a_machine_mutation_is_denied_for_the_other_team"
_FOREIGN = _M + "test_machine_detail_is_404_across_tenants"
_BK_ROLES = [_BK + "test_tenant_preserves_local_management"]
_BK_TEN = [_BK + "test_narrow_listing_wrong_tenant_origin_and_live_revocation"]
_WO = "tests/maintenance/test_admin_api.py::test_cross_tenant_and_mismatched_schedule_are_404_before_403"

_SPACE_STATES = {
    "active": [_F + "test_deactivating_is_allowed_once_the_bookings_are_cancelled_or_past"],
    "has_upcoming_bookings": [_F + "test_deactivating_a_space_with_upcoming_bookings_is_a_typed_409_naming_them"],
    "inactive": [_B + "test_inactive_space_is_terminal_and_preserves_bookings"],
}

EDIT_FLOW_MATRIX = {
    ("admin-machine-retire", "POST"): E(
        "Machine", states={
            "active": [_F + "test_retiring_a_machine_with_an_accepted_job_is_a_typed_409_and_then_succeeds_when_clear",
                       _F + "test_retiring_a_machine_with_an_upcoming_booking_is_a_typed_409"],
            "retired": [_G + "test_retiring_an_already_retired_machine_is_a_quiet_no_op"],
        }, roles=[_SWEEP], tenancy=[_FOREIGN]),
    ("admin-machine-detail", "PATCH"): E(
        "Machine", states={
            "active": [_M + "test_machine_type_is_immutable_on_patch"],
            "retired": [_M + "test_patching_a_retired_machine_is_a_typed_409_machine_retired"],
        }, roles=[_SWEEP], tenancy=[_FOREIGN]),
    ("admin-asset-warranty", "PUT"): E(
        "Warranty", states={"active": [_W + "test_asset_warranty_upsert_read_update_and_audit",
                                       _F + "test_warranty_cannot_expire_before_it_was_purchased"]},
        na={"expired": "the status is derived from the expiry date, never stored, so an expired warranty is edited exactly like a live one",
            "unknown": "the status is derived from the expiry date, never stored; a warranty with no expiry is edited like any other"},
        roles=[_W + "test_warranty_rbac_status_code_contract"],
        tenancy=[_W + "test_machine_warranty_operator_type_manager_tenant_and_module_contract"]),
    ("admin-bookable-space-deactivate", "POST"): E(
        "BookableSpace", states=_SPACE_STATES, roles=_BK_ROLES, tenancy=_BK_TEN),
    ("admin-bookable-space-detail", "PATCH"): E(
        "BookableSpace", states={
            "active": [_B + "test_space_workflows_allow_only_contract_fields_and_audit"],
            "has_upcoming_bookings": [_F + "test_repointing_the_machine_type_of_a_space_with_upcoming_bookings_is_refused"],
            "inactive": [_B + "test_inactive_space_is_terminal_and_preserves_bookings"],
        }, roles=_BK_ROLES, tenancy=_BK_TEN),
    ("admin-work-order-status", "POST"): E(
        "WorkOrder", states={
            "open": [_F + "test_cancelling_a_work_order_that_never_started_leaves_the_machine_in_its_manual_maintenance"],
            "in_progress": [_F + "test_cancelling_a_started_work_order_still_returns_the_machine"],
            "on_hold": [_F + "test_cancelling_a_started_work_order_still_returns_the_machine"],
        },
        na={"done": "done has no edge out (EDGES); move() answers a typed 400 for any target",
            "cancelled": "cancelled has no edge out (EDGES); move() answers a typed 400 for any target"},
        roles=[_WO], tenancy=[_WO]),
}
