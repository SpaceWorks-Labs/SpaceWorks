"""FLOW-PLATFORM evidence for the managed_hosting routes (decisions 1123, 1132).

The route KEYS are registered by FLOW-MONEY in ``matrix_money.py`` (one owner per key); that file imports this dict
and applies it over its seeded entries, so the evidence is written once, here, next to the platform matrix.
This module is deliberately not named ``matrix_*``: the guard loads only those as registries.
"""
from __future__ import annotations

from .matrix_kit import E
from .states import object_states

_PL = "tests/r2_superadmin_local/test_flow_audit_platform_plans.py::"
_H = "tests/r2_superadmin_local/test_flow_audit_platform_hosting.py::"
_S = "tests/r2_superadmin_local/test_flow_audit_platform_1132.py::"
_SW = "tests/r2_superadmin_local/test_hosting_switch_and_limits.py::"
_HT = "tests/r2_superadmin_local/test_hosting_type_236.py::"
_PD = "tests/limits_0120/test_platform_defaults.py::"
_EX = "tests/r2_superadmin_local/test_flow_hosting_extra_refund.py::"
_LS = "tests/limits_0120/test_limit_services_and_last_known.py::"
_ROLES = "tests/r2_superadmin_local/test_flow_audit_platform_roles.py::"
_GATE = "tests/backup/test_flow_audit_platform_control_gate.py::"
_244 = "tests/r2_superadmin_local/test_platform_role_matrix_244.py::"

PLAT = [_ROLES + "test_no_built_in_role_reaches_a_platform_only_write",
        _ROLES + "test_anonymous_is_refused_on_every_platform_only_write",
        _ROLES + "test_a_member_is_refused_on_every_platform_only_write",
        _244 + "test_no_built_in_role_reaches_the_platform_hosting_routes"]
SPACE_TENANCY = [_ROLES + "test_a_foreign_space_id_answers_exactly_like_an_unknown_one"]
NO_TENANT = {"tenancy": "Deployment-level object managed by the platform superadmin; there is no tenant id in the path."}
GLOBAL_SUPER = {"tenancy": "The platform superadmin addresses any space by design; every other actor is refused on every id by the role family."}


def _all(obj, *nodes):
    return {state: list(nodes) for state in object_states(obj)}


def _lc(live, closed):
    return {"live": list(live), "closed_or_archived": list(closed)}


MANAGED_HOSTING_EVIDENCE = {
    ("admin-makerspace-hosting-invoice-checkout", "POST"): E(
        "HostingInvoice",
        states=_all("HostingInvoice", _PL + "test_a_checkout_opens_only_for_an_open_invoice",
                    "tests/managed_hosting/test_checkout_idempotent_845.py::test_second_checkout_returns_the_live_session"),
        roles=[_PL + "test_billing_contacts_are_closed_to_a_foreign_space_a_foreign_invoice_and_a_plain_member"],
        tenancy=SPACE_TENANCY),
    ("admin-makerspace-hosting-invoices", "PATCH"): E(
        "HostingInvoice",
        states=_all("HostingInvoice", _PL + "test_a_space_manager_chooses_billing_contacts_in_any_invoice_status_but_only_authorized_ones"),
        roles=[_PL + "test_billing_contacts_are_closed_to_a_foreign_space_a_foreign_invoice_and_a_plain_member"],
        tenancy=[_PL + "test_billing_contacts_are_closed_to_a_foreign_space_a_foreign_invoice_and_a_plain_member", *SPACE_TENANCY]),
    ("admin-platform-hosting-billing-settings", "PATCH"): E(
        "generic",
        states=_lc([_PL + "test_billing_settings_change_is_audited_and_a_bad_value_changes_nothing"],
                   [_PL + "test_every_plan_route_is_a_404_while_plans_are_switched_off"]),
        na=NO_TENANT, roles=PLAT),
    ("admin-platform-hosting-invoice-payment", "POST"): E(
        "HostingInvoice", states=_all("HostingInvoice", _PL + "test_a_payment_is_recorded_only_against_an_open_invoice"),
        na=NO_TENANT, roles=PLAT),
    ("admin-platform-hosting-invoice-void", "POST"): E(
        "HostingInvoice", states=_all("HostingInvoice", _PL + "test_an_invoice_is_voided_only_while_open_and_with_a_reason"),
        na=NO_TENANT, roles=PLAT),
    ("admin-platform-hosting-invoice-extra-refund", "POST"): E(
        "HostingInvoice",
        states=_all("HostingInvoice", _EX + "test_only_a_payment_for_a_closed_invoice_can_be_refunded_once"),
        na=NO_TENANT, roles=[*PLAT[:3]]),
    ("admin-platform-hosting-invoices", "POST"): E(
        "generic",
        states=_lc([_PL + "test_an_invoice_is_raised_only_for_a_hosted_space",
                    _H + "test_invoice_numbering_is_serialized_across_spaces_by_a_transaction_lock"],
                   [_PL + "test_an_invoice_is_raised_only_for_a_hosted_space"]),
        na=NO_TENANT, roles=PLAT),
    ("admin-platform-hosting-plan", "PATCH"): E(
        "generic",
        states=_lc([_PL + "test_a_plan_is_editable_active_or_inactive_and_an_unknown_one_is_a_404",
                    _S + "test_a_downgrade_below_usage_succeeds_and_lists_the_spaces_over_the_new_limit",
                    _S + "test_a_dry_run_returns_the_same_summary_as_the_real_save_and_writes_nothing"],
                   [_PL + "test_a_plan_is_editable_active_or_inactive_and_an_unknown_one_is_a_404",
                    _S + "test_new_writes_over_the_new_limit_and_new_modules_are_still_refused"]),
        na=NO_TENANT, roles=PLAT),
    ("admin-platform-hosting-plans", "POST"): E(
        "generic",
        states={"live": [_PL + "test_a_plan_key_is_unique_and_a_bad_limit_changes_nothing"],
                "closed_or_archived": [_PL + "test_every_plan_route_is_a_404_while_plans_are_switched_off"]},
        na={**NO_TENANT}, roles=PLAT),
    ("admin-platform-hosting-switch", "PUT"): E(
        "generic",
        states=_lc([_SW + "test_switch_on_enables_plans_and_audits",
                    _S + "test_switching_hosting_off_lifts_trial_and_overdue_read_only_but_not_a_manual_one"],
                   [_SW + "test_env_override_forces_the_switch",
                    _S + "test_switching_hosting_on_or_leaving_it_on_lifts_nothing"]),
        na=NO_TENANT, roles=[_SW + "test_non_superadmin_cannot_change_rates_or_switch", *PLAT]),
    ("admin-platform-limit-defaults", "PUT"): E(
        "generic",
        states=_lc([_PD + "test_put_sets_clears_and_audits_the_change"],
                   [_PD + "test_put_refuses_unknown_boolean_or_malformed_values", _PD + "test_an_unchanged_put_writes_no_audit_row"]),
        na=NO_TENANT, roles=[_PD + "test_only_a_superadmin_may_read_or_write_defaults", *PLAT]),
    ("admin-platform-request-limit", "DELETE"): E(
        "generic",
        states=_lc([_SW + "test_throttle_override_applies_and_default_returns"],
                   [_SW + "test_throttle_bounds_and_audit_through_the_api"]),
        na=NO_TENANT, roles=[_SW + "test_non_superadmin_cannot_change_rates_or_switch", *PLAT]),
    ("admin-platform-request-limit", "PUT"): E(
        "generic",
        states=_lc([_SW + "test_throttle_override_applies_and_default_returns"],
                   [_SW + "test_throttle_bounds_and_audit_through_the_api"]),
        na=NO_TENANT, roles=[_SW + "test_non_superadmin_cannot_change_rates_or_switch", *PLAT]),
    ("admin-platform-space-limits-bulk", "POST"): E(
        "generic",
        states=_lc([_LS + "test_replace_and_bulk_write_the_same_audit_row"],
                   [_LS + "test_bulk_is_all_or_nothing_on_an_unknown_space", _LS + "test_bulk_endpoint_still_answers_409_for_an_unknown_space"]),
        na=GLOBAL_SUPER, roles=PLAT),
    ("admin-platform-space-plan-bulk", "POST"): E(
        "generic",
        states=_lc([_PL + "test_a_bulk_plan_assignment_with_one_own_space_assigns_nobody",
                    "tests/completeness/test_followups_248.py::test_bulk_plan_assignment_is_superadmin_only"],
                   [_PL + "test_a_bulk_plan_assignment_with_one_own_space_assigns_nobody",
                    "tests/completeness/test_followups_248.py::test_bulk_plan_assignment_refuses_an_unknown_space_with_failed_id"]),
        na=GLOBAL_SUPER, roles=PLAT),
    ("admin-space-hosting-type", "PUT"): E(
        "generic",
        states=_lc([_HT + "test_superadmin_changes_the_type_audited_and_others_cannot",
                    _H + "test_a_space_made_own_is_released_from_the_trial_read_only_the_hosting_machinery_set"],
                   [_H + "test_a_space_made_own_keeps_a_read_only_the_operator_set_by_hand",
                    _244 + "test_superadmin_validation_and_unknown_space_answers"]),
        na=GLOBAL_SUPER, roles=[_HT + "test_superadmin_changes_the_type_audited_and_others_cannot", *PLAT]),
    ("admin-space-limits", "PUT"): E(
        "generic",
        states=_lc([_SW + "test_space_override_beats_plan_and_default_and_is_audited",
                    _PD + "test_the_space_override_wins_including_no_limit"],
                   [_244 + "test_superadmin_validation_and_unknown_space_answers",
                    _PD + "test_put_refuses_unknown_boolean_or_malformed_values"]),
        na=GLOBAL_SUPER, roles=PLAT),
    ("admin-space-plan", "DELETE"): E(
        "generic",
        states=_lc([_PL + "test_removing_a_plan_is_idempotent_and_audits_only_a_real_removal"],
                   [_PL + "test_removing_a_plan_is_idempotent_and_audits_only_a_real_removal"]),
        na=GLOBAL_SUPER, roles=PLAT),
    ("admin-space-plan", "PUT"): E(
        "generic",
        states=_lc([_PL + "test_only_an_active_plan_can_be_assigned_and_only_to_a_hosted_space",
                    _H + "test_a_space_made_own_is_released_from_the_trial_read_only_the_hosting_machinery_set"],
                   [_PL + "test_only_an_active_plan_can_be_assigned_and_only_to_a_hosted_space"]),
        na=GLOBAL_SUPER, roles=PLAT),
    ("managed_hosting_spacehostingtype_limits", "*"): E(
        "generic",
        states=_lc(["tests/open_items_0120/test_limits_polish.py::test_setting_the_first_storage_limit_through_the_console_backfills"],
                   [_GATE + "test_a_non_superuser_never_reaches_a_platform_control_page_and_a_post_changes_nothing"]),
        na=GLOBAL_SUPER, roles=[_GATE + "test_anonymous_callers_never_reach_a_platform_control_page",
                                _GATE + "test_a_non_superuser_never_reaches_a_platform_control_page_and_a_post_changes_nothing"]),
}
