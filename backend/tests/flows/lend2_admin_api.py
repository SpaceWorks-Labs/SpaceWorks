"""GAP-LEND2 promotion of the seeded `admin_api` inventory-image, guest-pass and bulk-decision routes (decision 1150).

Same pattern as ``platform_admin_api.py``: the matrix file keeps the KEYS and calls ``apply(EDIT_FLOW_MATRIX)`` at its
end, which replaces the heuristic GENERATED-SEED entry of every key listed here with the reviewed evidence below. Every
node id is an existing test. This module is not named ``matrix_*`` so the guard does not load it as a registry.
"""
from __future__ import annotations

from .matrix_kit import E

_B = "tests/admin_api/test_gap_lend2_bulk.py::"
_BL = "tests/completeness/test_bulk_lookup_contract.py::"
_GP = "tests/admin_api/test_gap_lend2_guest_passes.py::"
_IM = "tests/admin_api/test_gap_lend2_images_legal.py::"
_PI = "tests/test_public_images.py::"
_BULK_ROLES = [_B + "test_every_catalogue_role_gets_exactly_its_authority_on_every_bulk_decision",
               _B + "test_anonymous_is_refused_on_every_bulk_decision"]
_BULK_TEN = [_BL + "test_missing_and_foreign_bulk_rows_have_identical_contract_and_roll_back"]
_BULK_CLOSED = [_B + "test_an_already_decided_row_fails_the_whole_batch_and_changes_nothing"]
_BULK_DEFECT = [_B + "test_a_caller_without_authority_is_refused_before_the_body_is_validated"]  # fixed in FIX-W6-B (1169): authorize first
_IMG_ROLES = [_IM + "test_every_catalogue_role_gets_exactly_its_authority_on_the_inventory_image_routes",
              _IM + "test_anonymous_is_refused_on_the_inventory_image_routes"]
_IMG_TEN = [_IM + "test_a_foreign_product_answers_exactly_like_a_missing_one"]
_IMG_ARCH = [_IM + "test_an_archived_product_takes_an_image_and_clears_it_with_audit_and_stays_archived"]


def _bulk(live):
    return E("generic", states={"live": live, "closed_or_archived": _BULK_CLOSED},
             roles=_BULK_ROLES, tenancy=_BULK_TEN, seen=_BULK_DEFECT)


EVIDENCE = {
    ("admin-bulk-bookings", "POST"): _bulk([_BL + "test_real_bulk_module_disable_restore_retains_rows_and_restores_decisions"]),
    ("admin-bulk-refund-cases", "POST"): _bulk([_BL + "test_real_refund_bulk_decline_survives_removed_payment_rail"]),
    ("admin-bulk-requests", "POST"): _bulk(["tests/completeness/test_counters_and_scope_242.py::test_bulk_decision_is_all_or_nothing_and_names_the_failing_id",
                                           _B + "test_one_closed_row_among_open_ones_rolls_every_row_back"]),
    ("admin-guest-certification-revoke", "POST"): E(
        "generic",
        na={"live": "Retired tombstone (RetiredCertificationView): every call answers 410 certifications_retired before any lookup, so no object state exists.",
            "closed_or_archived": "Retired tombstone: the 410 answers before any lookup, so a closed grant is never read.",
            "roles": "Retired tombstone: the same 410 for every caller including anonymous (proved in the test cited under seen).",
            "tenancy": "Retired tombstone: no id is resolved, so a foreign id cannot differ from a missing one."},
        seen=[_GP + "test_guest_certification_revoke_is_a_410_tombstone_for_every_caller_and_writes_nothing"]),
    ("admin-guest-pass-policy", "PATCH"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_guest_pass_api.py::test_staff_issue_list_policy_and_revoke_round_trip"],
                "closed_or_archived": ["tests/parity_0120/fixes/test_waiver_gate_policy.py::test_other_fields_are_400_while_passes_are_off",
                                       "tests/makerspaces/test_guest_pass_api.py::test_every_staff_route_is_404_while_the_capability_is_off"]},
        roles=["tests/makerspaces/test_guest_pass_api.py::test_every_staff_route_is_404_while_the_capability_is_off"],
        tenancy=["tests/makerspaces/test_guest_pass_api.py::test_every_staff_route_is_404_while_the_capability_is_off"]),
    ("admin-guest-pass-sale", "POST"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_guest_pass_conditions_244.py::test_desk_sale_is_404_while_only_day_passes_is_off_but_issue_still_works",
                         _GP + "test_every_catalogue_role_gets_exactly_its_authority_on_the_desk_sale"],
                "closed_or_archived": [_GP + "test_an_archived_or_inactive_product_cannot_be_sold_and_nothing_is_written"]},
        roles=[_GP + "test_every_catalogue_role_gets_exactly_its_authority_on_the_desk_sale",
               _GP + "test_anonymous_is_refused_on_the_desk_sale_and_waiver"],
        tenancy=["tests/makerspaces/test_guest_pass_conditions_244.py::test_desk_sale_is_404_while_only_day_passes_is_off_but_issue_still_works"]),
    ("admin-guest-pass-waiver", "POST"): E(
        "generic",
        states={"live": [_GP + "test_a_revoked_pass_takes_no_waiver_and_a_live_one_takes_it_once_per_version",
                         _GP + "test_every_catalogue_role_gets_exactly_its_authority_on_the_desk_waiver"],
                "closed_or_archived": [_GP + "test_a_revoked_pass_takes_no_waiver_and_a_live_one_takes_it_once_per_version"]},
        roles=[_GP + "test_every_catalogue_role_gets_exactly_its_authority_on_the_desk_waiver",
               _GP + "test_anonymous_is_refused_on_the_desk_sale_and_waiver",
               "tests/makerspaces/test_guest_pass_conditions_244.py::test_roles_without_manage_members_cannot_revoke_or_stamp_a_waiver"],
        tenancy=[_GP + "test_a_foreign_pass_and_a_missing_pass_get_the_same_404_on_the_desk_waiver"]),
    ("admin-inventory-image", "POST"): E(
        "generic", states={"live": [_PI + "test_inventory_image_upload_attach_and_public_serializer"], "closed_or_archived": _IMG_ARCH},
        roles=_IMG_ROLES, tenancy=_IMG_TEN),
    ("admin-inventory-image", "PUT"): E(
        "generic", states={"live": [_PI + "test_inventory_image_upload_attach_and_public_serializer"], "closed_or_archived": _IMG_ARCH},
        roles=_IMG_ROLES, tenancy=_IMG_TEN),
    ("admin-inventory-image", "DELETE"): E(
        "generic", states={"live": [_PI + "test_inventory_image_delete_clears_key_and_audits"], "closed_or_archived": _IMG_ARCH},
        roles=_IMG_ROLES, tenancy=_IMG_TEN),
}


def apply(matrix):
    """Replace the seeded entry of every key of this module that lives in ``matrix``."""
    for key, entry in EVIDENCE.items():
        if key in matrix:
            matrix[key] = entry
