"""Edit-flow registry for the `groupings` module (decision 1123). GENERATED-SEED: promote `seen` evidence
into `states`/`roles`/`tenancy` as the FLOW lane reviews it; missing states count as uncovered."""
from tests.flows.matrix_kit import E

EDIT_FLOW_MATRIX = {
    ("admin-eligibility-area", "PUT"): E(
        "EligibilityRule", states={"unset": ["tests/groupings/test_eligibility.py::test_settings_api_roundtrip_audit_and_refusals"], "set": ["tests/groupings/test_eligibility.py::test_settings_api_roundtrip_audit_and_refusals"]}, roles=["tests/groupings/test_eligibility.py::test_settings_api_roundtrip_audit_and_refusals"], tenancy=["tests/groupings/test_eligibility.py::test_settings_api_roundtrip_audit_and_refusals"]),
    ("admin-grouping-dimension", "PATCH"): E(
        "GroupingDimension", states={"live": ["tests/groupings/test_flow_member_groupings_edit_states.py::test_dimension_rename_to_a_live_twins_name_is_400_and_restore_into_a_taken_name_is_400"], "archived": ["tests/groupings/test_flow_member_groupings_edit_states.py::test_dimension_rename_to_a_live_twins_name_is_400_and_restore_into_a_taken_name_is_400"]}, roles=["tests/groupings/test_flow_member_groupings_edit_states.py::test_value_and_dimension_patch_roles_and_tenancy"], tenancy=["tests/groupings/test_flow_member_groupings_edit_states.py::test_value_and_dimension_patch_roles_and_tenancy"]),
    ("admin-grouping-dimensions", "POST"): E(
        "GroupingDimension", states={"live": ["tests/groupings/test_groupings_api.py::test_a_flat_dimension_refuses_nesting_and_duplicates", "tests/groupings/test_groupings_api.py::test_dimension_value_lifecycle_is_audited"]},
        roles=["tests/groupings/test_groupings_api.py::test_switch_off_is_404_and_no_action_is_403"], tenancy=["tests/groupings/test_groupings_api.py::test_other_tenants_staff_get_404"],
        na={"archived": "Creating a dimension has no existing dimension; an archived twin only frees its name (tested in the rename/restore test)."}),
    ("admin-grouping-value", "PATCH"): E(
        "GroupingValue", states={"live": ["tests/groupings/test_flow_member_groupings_edit_states.py::test_value_rename_to_a_live_sibling_is_400_a_cousin_name_is_allowed_and_restore_checks_the_name"], "archived": ["tests/groupings/test_flow_member_groupings_edit_states.py::test_value_rename_to_a_live_sibling_is_400_a_cousin_name_is_allowed_and_restore_checks_the_name"], "has_children": ["tests/groupings/test_flow_member_groupings_edit_states.py::test_value_rename_to_a_live_sibling_is_400_a_cousin_name_is_allowed_and_restore_checks_the_name"]}, roles=["tests/groupings/test_flow_member_groupings_edit_states.py::test_value_and_dimension_patch_roles_and_tenancy"], tenancy=["tests/groupings/test_flow_member_groupings_edit_states.py::test_value_and_dimension_patch_roles_and_tenancy"]),
    ("admin-smart-groups", "POST"): E(
        "SmartGroup", roles=["tests/groupings/test_security_fixes.py::test_a_smart_group_writes_are_space_wide_only", "tests/groupings/test_groupings_api.py::test_switch_off_is_404_and_no_action_is_403"],
        tenancy=["tests/groupings/test_groupings_api.py::test_other_tenants_staff_get_404"],
        na={"live": "Creating a smart group has no existing group state.", "archived": "Creating a smart group has no existing group state.",
            "used_by_plan": "Creating a smart group has no existing group state."}),
}
