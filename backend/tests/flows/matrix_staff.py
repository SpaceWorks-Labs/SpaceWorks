"""FLOW-STAFF (decisions 1122/1123): staff authority and people-editing routes."""
from __future__ import annotations

from .matrix_kit import E

_M = "tests/admin_api/test_flow_staff_matrix_1_0_0.py::"
_F = "tests/admin_api/test_flow_staff_1_0_0.py::"
_A = "tests/admin_api/test_staff_roles_api.py::"
ROWS = _M + "test_staff_role_rows_by_state"
FAMILIES = _M + "test_staff_role_routes_refuse_other_role_families"
FOREIGN = _M + "test_staff_role_routes_hide_foreign_ids"
INV = _M + "test_invitation_routes_by_state"
INV_ROLES = _M + "test_invitation_routes_role_families_and_tenancy"
SETS = _M + "test_role_set_and_scope_routes_by_staff_row_state"
SETS_ROLES = _M + "test_role_set_and_scope_routes_role_families_and_tenancy"

_ROW = {"active": [ROWS], "revoked": [ROWS]}

EDIT_FLOW_MATRIX = {
    ("admin-staff-roles", "POST"): E(
        "StaffRow", states={"active": [_A + "test_grant_only_to_a_community_member"],
                            "revoked": [_A + "test_grant_only_to_a_community_member"]},
        roles=[FAMILIES], tenancy=[FOREIGN]),
    ("admin-staff-roles-detail", "PATCH"): E("StaffRow", states=_ROW, roles=[FAMILIES], tenancy=[FOREIGN]),
    ("admin-staff-roles-revoke", "POST"): E("StaffRow", states=_ROW, roles=[FAMILIES], tenancy=[FOREIGN]),
    ("admin-staff-roles-restore", "POST"): E("StaffRow", states=_ROW, roles=[FAMILIES], tenancy=[FOREIGN]),
    ("admin-staff-roles-bulk-invite", "POST"): E(
        "StaffInvitation", states={"open": [FAMILIES], "expired": [FAMILIES], "accepted": [FAMILIES],
                                   "revoked": [FAMILIES]},
        roles=[FAMILIES], tenancy=[FOREIGN]),
    ("admin-staff-invitation-resend", "POST"): E(
        "StaffInvitation", states={s: [INV] for s in ("open", "expired", "accepted", "revoked")},
        roles=[INV_ROLES], tenancy=[INV_ROLES]),
    ("admin-staff-invitation-revoke", "POST"): E(
        "StaffInvitation", states={s: [INV] for s in ("open", "expired", "accepted", "revoked")},
        roles=[INV_ROLES], tenancy=[INV_ROLES]),
    ("auth-staff-invitation-accept", "POST"): E(
        "StaffInvitation", states={s: [_M + "test_accept_invitation_by_state_and_wrong_space"]
                                  for s in ("open", "expired", "accepted", "revoked")},
        na={"roles": "Any signed-in person may redeem their own invitation; the email proof is the gate."},
        tenancy=[_M + "test_accept_invitation_by_state_and_wrong_space"]),
    ("admin-membership-role-assign", "PATCH"): E("StaffRow", states={s: [SETS] for s in ("active", "revoked")},
                                                 roles=[SETS_ROLES], tenancy=[SETS_ROLES]),
    ("admin-membership-role-m2", "PATCH"): E("StaffRow", states={s: [SETS] for s in ("active", "revoked")},
                                             roles=[SETS_ROLES], tenancy=[SETS_ROLES]),
    ("admin-membership-machine-scope", "PUT"): E("StaffRow", states={s: [SETS] for s in ("active", "revoked")},
                                                 roles=[SETS_ROLES], tenancy=[SETS_ROLES]),
    ("admin-membership-revoke", "DELETE"): E(
        "StaffRow", states={s: [_M + "test_legacy_membership_delete_by_state"] for s in ("active", "revoked")},
        roles=[_F + "test_legacy_membership_revoke_is_403_for_staff_without_manage_makerspace_and_404_across_tenants"],
        tenancy=[_F + "test_legacy_membership_revoke_is_403_for_staff_without_manage_makerspace_and_404_across_tenants"]),
    ("user-restrict", "POST"): E(
        "Account", states={s: [_M + "test_access_routes_by_account_state_and_role_families"]
                           for s in ("active", "restricted")},
        roles=[_M + "test_access_routes_by_account_state_and_role_families"],
        na={"tenancy": "Platform-superadmin-only route over global accounts; no tenant id in the path."}),
    ("user-restore-access", "POST"): E(
        "Account", states={s: [_M + "test_access_routes_by_account_state_and_role_families"]
                           for s in ("active", "restricted")},
        roles=[_M + "test_access_routes_by_account_state_and_role_families"],
        na={"tenancy": "Platform-superadmin-only route over global accounts; no tenant id in the path."}),
    ("admin-user-reset-password", "POST"): E(
        "Account", states={s: [_M + "test_reset_password_by_account_state_and_tenancy"]
                           for s in ("active", "restricted")},
        roles=[_F + "test_reset_password_is_403_for_staff_without_manage_makerspace"],
        tenancy=[_M + "test_reset_password_by_account_state_and_tenancy"]),
}

_RW = _M + "test_retired_staff_writers_refuse_in_every_case"
for _name in ("space-managers", "inventory-managers", "machine-managers", "event-managers",
              "booking-managers", "handover"):
    EDIT_FLOW_MATRIX[(f"admin-users-{_name}", "POST")] = E(
        "StaffRow", na={"active": "Retired writer: refuses every call whatever the row state.",
                        "revoked": "Retired writer: refuses every call whatever the row state."},
        roles=[_RW], tenancy=[_RW])

_P = "tests/admin_api/test_flow_staff_people_1_0_0.py::"
_MEMBER_STATE = _P + "test_member_row_routes_by_state"
_MEMBER_ROLES = _P + "test_member_row_routes_role_families_and_tenancy"
for _route, _method in (("admin-membership-verify", "POST"), ("admin-membership-unverify", "POST"),
                        ("admin-membership-capabilities", "PATCH"), ("admin-membership-revoke-m2", "POST")):
    EDIT_FLOW_MATRIX[(_route, _method)] = E(
        "CommunityMembership", states={"active": [_MEMBER_STATE], "revoked": [_MEMBER_STATE]},
        roles=[_MEMBER_ROLES], tenancy=[_MEMBER_ROLES])
_MFA = _P + "test_mfa_reset_by_staff_row_state_role_families_and_tenancy"
EDIT_FLOW_MATRIX[("admin-staff-roles-mfa-reset", "POST")] = E(
    "StaffRow", states={"active": [_MFA], "revoked": [_MFA]}, roles=[_MFA], tenancy=[_MFA])

_U = "tests/admin_api/test_flow_staff_units_1_0_0.py::"
_UNIT_STATE = _U + "test_member_unit_routes_by_unit_state"
_UNIT_ROLES = _U + "test_member_unit_routes_role_families_and_tenancy"
for _route, _method in (("admin-member-units", "POST"), ("admin-member-unit", "PATCH"), ("admin-member-unit-move", "POST"),
                        ("admin-member-unit-archive", "POST"), ("admin-member-unit-restore", "POST"),
                        ("admin-member-unit-levels", "PUT")):
    EDIT_FLOW_MATRIX[(_route, _method)] = E(
        "MemberUnit", states={"active": [_UNIT_STATE], "archived": [_UNIT_STATE]},
        roles=[_UNIT_ROLES], tenancy=[_UNIT_ROLES])

_N = "tests/admin_api/test_flow_staff_membership_1_0_0.py::"
_PLAN, _PLAN_R = _N + "test_plan_and_term_routes_by_state", _N + "test_plan_and_term_routes_role_families_and_tenancy"
_TITLE, _TITLE_R = _N + "test_title_routes_by_state", _N + "test_title_routes_role_families_and_tenancy"
_ERASE = _N + "test_erasure_decisions_by_request_state_role_families_and_tenancy"
_NEW = "A newly created row has no earlier state."
EDIT_FLOW_MATRIX.update({
    ("admin-membership-plans", "POST"): E("MembershipPlan", states={"active": [_PLAN]}, na={"archived": _NEW, "inactive": _NEW},
                                          roles=[_PLAN_R], tenancy=[_PLAN_R]),
    ("admin-membership-plan-archive", "POST"): E("MembershipPlan", states={"active": [_PLAN], "archived": [_PLAN], "inactive": [_PLAN]},
                                                 roles=[_PLAN_R], tenancy=[_PLAN_R]),
    ("admin-membership-plan-archive", "DELETE"): E("MembershipPlan", states={"active": [_PLAN], "archived": [_PLAN], "inactive": [_PLAN]},
                                                   roles=[_PLAN_R], tenancy=[_PLAN_R]),
    ("admin-membership-terms", "POST"): E("CommunityMembership", states={"active": [_PLAN], "revoked": [_PLAN]},
                                          roles=[_PLAN_R], tenancy=[_PLAN_R]),
    ("admin-membership-term-cancel", "POST"): E("MembershipTerm", states={"active": [_PLAN], "cancelled": [_PLAN]},
                                                roles=[_PLAN_R], tenancy=[_PLAN_R]),
    ("admin-membership-titles", "POST"): E("MembershipTitle", states={"active": [_TITLE]}, na={"archived": _NEW},
                                           roles=[_TITLE_R], tenancy=[_TITLE_R]),
    ("admin-membership-title-detail", "PATCH"): E("MembershipTitle", states={"active": [_TITLE], "archived": [_TITLE]},
                                                  roles=[_TITLE_R], tenancy=[_TITLE_R]),
    ("admin-membership-title-detail", "DELETE"): E("MembershipTitle", states={"active": [_TITLE], "archived": [_TITLE]},
                                                   roles=[_TITLE_R], tenancy=[_TITLE_R]),
    ("admin-membership-title-assignments", "POST"): E("MembershipTitle", states={"active": [_TITLE], "archived": [_TITLE]},
                                                      roles=[_TITLE_R], tenancy=[_TITLE_R]),
    ("admin-membership-title-unassign", "DELETE"): E("MembershipTitle", states={"active": [_TITLE], "archived": [_TITLE]},
                                                     roles=[_TITLE_R], tenancy=[_TITLE_R]),
    ("admin-membership-erasure-approve", "POST"): E("ErasureRequest", states={"requested": [_ERASE], "decided": [_ERASE]},
                                                    roles=[_ERASE], tenancy=[_ERASE]),
    ("admin-membership-erasure-reject", "POST"): E("ErasureRequest", states={"requested": [_ERASE], "decided": [_ERASE]},
                                                   roles=[_ERASE], tenancy=[_ERASE]),
})

_D = "tests/admin_api/test_flow_staff_desk_1_0_0.py::"
_CREATE = _D + "test_membership_create_by_membership_state_role_families_and_tenancy"
_WALK = _D + "test_walk_in_create_role_families_and_tenancy"
_CLAIM = _D + "test_claim_code_routes_by_code_state_role_families_and_tenancy"
_LINK = "tests/admin_api/test_walk_in_account_link_f7.py::"
_ASSIGN = _U + "test_unit_assignment_and_scope_routes_by_unit_state_role_families_and_tenancy"
_ORG = "tests/organizations/test_self_governance.py::"
EDIT_FLOW_MATRIX.update({
    ("admin-membership-list-create", "POST"): E("CommunityMembership", states={"active": [_CREATE], "revoked": [_CREATE]},
                                                roles=[_CREATE], tenancy=[_CREATE]),
    ("admin-walk-in-member-create", "POST"): E(
        "generic", na={"live": "Creates a new person record; there is no earlier object state.",
                       "closed_or_archived": "Creates a new person record; there is no earlier object state."},
        roles=[_WALK], tenancy=[_WALK]),
    ("admin-walk-in-account-link", "POST"): E(
        "generic", states={"live": [_LINK + "test_a_walk_in_gets_a_link_redeems_it_once_and_keeps_their_record"],
                           "closed_or_archived": [_LINK + "test_refusals_roles_tenancy_and_the_daily_limit"]},
        roles=[_LINK + "test_refusals_roles_tenancy_and_the_daily_limit"],
        tenancy=[_LINK + "test_refusals_roles_tenancy_and_the_daily_limit"]),
    ("admin-member-claim-code-list-create", "POST"): E(
        "ClaimCode", states={"active": [_CLAIM]},
        na={"revoked": "Issuing never reads a revoked code; it mints a new row (a prior active code is retired)."},
        roles=[_CLAIM], tenancy=[_CLAIM]),
    ("admin-member-claim-code-revoke", "POST"): E("ClaimCode", states={"active": [_CLAIM], "revoked": [_CLAIM]},
                                                  roles=[_CLAIM], tenancy=[_CLAIM]),
    ("admin-membership-unit", "PUT"): E("MemberUnit", states={"active": [_ASSIGN], "archived": [_ASSIGN]},
                                        roles=[_ASSIGN], tenancy=[_ASSIGN]),
    ("admin-staff-unit-scope", "PUT"): E("MemberUnit", states={"active": [_ASSIGN], "archived": [_ASSIGN]},
                                         roles=[_ASSIGN], tenancy=[_ASSIGN]),
    ("admin-organization-membership-detail", "PATCH"): E(
        "OrgMembership",
        states={"active": [_ORG + "test_another_governor_allows_transfer_but_cannot_escalate",
                           _ORG + "test_last_governor_cannot_be_removed"],
                "suspended": [_ORG + "test_suspended_grants_cannot_be_reactivated_by_weaker_governor"]},
        roles=[_ORG + "test_another_governor_allows_transfer_but_cannot_escalate",
               _ORG + "test_sensitive_http_mutations_require_recent_reauth"],
        tenancy=[_ORG + "test_other_organization_membership_is_not_mutable",
                 "tests/organizations/test_cross_audit_governance_cx9_wp4.py::test_foreign_membership_id_is_identical_to_missing_with_recent_proof"]),
})

_C = "tests/admin_api/test_flow_staff_cards_1_0_0.py::"
_MC, _MC_R = _C + "test_member_card_routes_by_card_state", _C + "test_member_card_routes_role_families_and_tenancy"
_SC, _SC_R = _C + "test_staff_card_routes_by_card_state", _C + "test_staff_card_routes_role_families_and_tenancy"
for _route in ("admin-member-card-issue", "admin-member-card-reissue", "admin-member-card-revoke",
               "admin-member-card-print", "admin-member-cards-sheet", "admin-member-card-resolve"):
    EDIT_FLOW_MATRIX[(_route, "POST")] = E("MemberCard", states={"active": [_MC], "revoked": [_MC]},
                                           roles=[_MC_R], tenancy=[_MC_R])
EDIT_FLOW_MATRIX[("admin-member-card-template", "PUT")] = E(
    "MemberCard", na={"active": "The layout is space-wide; the route never reads a card.",
                      "revoked": "The layout is space-wide; the route never reads a card."},
    roles=[_MC_R], tenancy=[_MC_R])
for _route in ("admin-staff-cards", "admin-staff-cards-bulk-issue", "admin-staff-card-reissue",
               "admin-staff-card-revoke"):
    EDIT_FLOW_MATRIX[(_route, "POST")] = E("StaffCard", states={"active": [_SC], "revoked": [_SC]},
                                           roles=[_SC_R], tenancy=[_SC_R])

_G = "tests/admin_api/test_flow_staff_groups_1_0_0.py::"
_GV, _GV_R = _G + "test_grouping_scope_and_member_values_by_value_state", _G + "test_grouping_scope_and_member_values_role_families_and_tenancy"
_PU = _G + "test_plan_units_by_unit_state_role_families_and_tenancy"
for _route in ("admin-staff-grouping-scope", "admin-membership-groupings"):
    EDIT_FLOW_MATRIX[(_route, "PUT")] = E("GroupingValue", states={s: [_GV] for s in ("live", "archived", "has_children")},
                                          roles=[_GV_R], tenancy=[_GV_R])
EDIT_FLOW_MATRIX[("admin-plan-units", "PUT")] = E("MemberUnit", states={"active": [_PU], "archived": [_PU]},
                                                  roles=[_PU], tenancy=[_PU])

_I = "tests/admin_api/test_flow_staff_import_1_0_0.py::"
_IM = _I + "test_member_import_by_row_state_role_families_and_tenancy"
_IR = _I + "test_import_review_decisions_by_review_state_role_families_and_tenancy"
_RB = _I + "test_register_bulk_by_membership_state_role_families_and_tenancy"
for _route in ("admin-member-import-preview", "admin-member-import-apply"):
    EDIT_FLOW_MATRIX[(_route, "POST")] = E("ImportedRow", states={"new": [_IM], "existing": [_IM]},
                                           roles=[_IM], tenancy=[_IM])
for _route in ("admin-member-import-review-approve", "admin-member-import-review-reject"):
    EDIT_FLOW_MATRIX[(_route, "POST")] = E("ImportReview", states={"pending": [_IR], "decided": [_IR]},
                                           roles=[_IR], tenancy=[_IR])
EDIT_FLOW_MATRIX[("admin-member-register-bulk", "POST")] = E(
    "CommunityMembership", states={"active": [_RB], "revoked": [_RB]}, roles=[_RB], tenancy=[_RB])

_PF = "tests/admin_api/test_flow_staff_platform_1_0_0.py::"
_PA, _PA_R = _PF + "test_platform_account_routes_by_account_state", _PF + "test_platform_account_routes_refuse_every_tenant_role"
for _route in ("admin-platform-account-disable", "admin-platform-account-enable", "admin-platform-account-reset-two-step"):
    EDIT_FLOW_MATRIX[(_route, "POST")] = E(
        "PlatformAccount", states={"active": [_PA], "disabled": [_PA]}, roles=[_PA_R],
        na={"tenancy": "Platform-superadmin-only route over global accounts; no tenant id in the path."})

_T = "tests/admin_api/test_flow_staff_term_edits_1_0_0.py::"
_TS, _TR = _T + "test_extend_pause_and_record_by_membership_state", _T + "test_extend_pause_and_record_role_families_and_tenancy"
for _route, _method in (("admin-membership-extend", "POST"), ("admin-membership-pause", "POST"),
                        ("admin-membership-pause", "DELETE"), ("admin-membership-record", "PUT")):
    EDIT_FLOW_MATRIX[(_route, _method)] = E("CommunityMembership", states={"active": [_TS], "revoked": [_TS]},
                                            roles=[_TR], tenancy=[_TR])
