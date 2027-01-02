"""Edit-flow registry for the `analytics` module (decision 1123). GENERATED-SEED: promote `seen` evidence
into `states`/`roles`/`tenancy` as the FLOW lane reviews it; missing states count as uncovered."""
from tests.flows.matrix_kit import E

EDIT_FLOW_MATRIX = {
    ("admin-makerspace-analytics-connection", "PATCH"): E(
        "AnalyticsLogin", states={"no_login": ["tests/analytics/test_flow_member_login_states.py::test_connection_patch_with_and_without_a_login_validates_and_never_touches_the_login"], "has_login": ["tests/analytics/test_flow_member_login_states.py::test_connection_patch_with_and_without_a_login_validates_and_never_touches_the_login"]}, roles=['tests/analytics/test_flow_member_login_states.py::test_connection_and_login_edits_refuse_other_roles_spaces_and_anonymous_and_change_nothing', 'tests/analytics/test_login_gate_before_ddl.py::test_rotate_and_revoke_refuse_missing_authority_before_any_ddl'], tenancy=['tests/analytics/test_flow_member_login_states.py::test_connection_and_login_edits_refuse_other_roles_spaces_and_anonymous_and_change_nothing', 'tests/analytics/test_login_gate_before_ddl.py::test_rotate_and_revoke_refuse_missing_authority_before_any_ddl']),
    ("admin-makerspace-analytics-login", "DELETE"): E(
        "AnalyticsLogin", states={"no_login": ["tests/analytics/test_flow_member_login_states.py::test_login_lifecycle_create_conflict_rotate_revoke_missing_and_recreate"], "has_login": ["tests/analytics/test_flow_member_login_states.py::test_login_lifecycle_create_conflict_rotate_revoke_missing_and_recreate"]}, roles=['tests/analytics/test_flow_member_login_states.py::test_connection_and_login_edits_refuse_other_roles_spaces_and_anonymous_and_change_nothing', 'tests/analytics/test_login_gate_before_ddl.py::test_rotate_and_revoke_refuse_missing_authority_before_any_ddl'], tenancy=['tests/analytics/test_flow_member_login_states.py::test_connection_and_login_edits_refuse_other_roles_spaces_and_anonymous_and_change_nothing', 'tests/analytics/test_login_gate_before_ddl.py::test_rotate_and_revoke_refuse_missing_authority_before_any_ddl']),
    ("admin-makerspace-analytics-login", "POST"): E(
        "AnalyticsLogin", states={"no_login": ["tests/analytics/test_flow_member_login_states.py::test_login_lifecycle_create_conflict_rotate_revoke_missing_and_recreate", "tests/analytics/test_flow_member_login_states.py::test_a_failed_provisioning_changes_nothing_and_is_a_typed_503"], "has_login": ["tests/analytics/test_flow_member_login_states.py::test_login_lifecycle_create_conflict_rotate_revoke_missing_and_recreate", "tests/analytics/test_flow_member_login_states.py::test_a_failed_provisioning_changes_nothing_and_is_a_typed_503"]}, roles=['tests/analytics/test_flow_member_login_states.py::test_connection_and_login_edits_refuse_other_roles_spaces_and_anonymous_and_change_nothing', 'tests/analytics/test_login_gate_before_ddl.py::test_rotate_and_revoke_refuse_missing_authority_before_any_ddl'], tenancy=['tests/analytics/test_flow_member_login_states.py::test_connection_and_login_edits_refuse_other_roles_spaces_and_anonymous_and_change_nothing', 'tests/analytics/test_login_gate_before_ddl.py::test_rotate_and_revoke_refuse_missing_authority_before_any_ddl']),
    ("admin-makerspace-analytics-login-rotate", "POST"): E(
        "AnalyticsLogin", states={"no_login": ["tests/analytics/test_flow_member_login_states.py::test_login_lifecycle_create_conflict_rotate_revoke_missing_and_recreate", "tests/analytics/test_flow_member_login_states.py::test_a_failed_provisioning_changes_nothing_and_is_a_typed_503"], "has_login": ["tests/analytics/test_flow_member_login_states.py::test_login_lifecycle_create_conflict_rotate_revoke_missing_and_recreate", "tests/analytics/test_flow_member_login_states.py::test_a_failed_provisioning_changes_nothing_and_is_a_typed_503"]}, roles=['tests/analytics/test_flow_member_login_states.py::test_connection_and_login_edits_refuse_other_roles_spaces_and_anonymous_and_change_nothing', 'tests/analytics/test_login_gate_before_ddl.py::test_rotate_and_revoke_refuse_missing_authority_before_any_ddl'], tenancy=['tests/analytics/test_flow_member_login_states.py::test_connection_and_login_edits_refuse_other_roles_spaces_and_anonymous_and_change_nothing', 'tests/analytics/test_login_gate_before_ddl.py::test_rotate_and_revoke_refuse_missing_authority_before_any_ddl']),
    ("admin-makerspace-grafana-connection", "PATCH"): E(
        "generic",
    ),
    ("admin-makerspace-grafana-test", "POST"): E(
        "generic",
    ),
    ("admin-makerspace-grafana-token", "DELETE"): E(
        "generic",
    ),
    ("admin-makerspace-grafana-token", "POST"): E(
        "generic",
    ),
    ("admin-makerspace-telemetry", "PATCH"): E(
        "generic",
        states={"live": ["tests/analytics/test_telemetry_isolation.py::test_space_manager_cannot_read_or_write_another_space_or_the_platform"]},
        roles=["tests/analytics/test_telemetry_isolation.py::test_space_manager_cannot_read_or_write_another_space_or_the_platform"],
        tenancy=["tests/analytics/test_telemetry_isolation.py::test_space_manager_cannot_read_or_write_another_space_or_the_platform"],
    ),
    ("admin-platform-analytics-connection", "PATCH"): E(
        "AnalyticsLogin", states={"no_login": ["tests/analytics/test_flow_member_login_states.py::test_connection_patch_with_and_without_a_login_validates_and_never_touches_the_login"], "has_login": ["tests/analytics/test_flow_member_login_states.py::test_connection_patch_with_and_without_a_login_validates_and_never_touches_the_login"]}, roles=['tests/analytics/test_login_gate_before_ddl.py::test_the_platform_route_is_refused_to_a_space_manager_and_no_role_is_created'], na={"tenancy": "Platform scope has no makerspace id in the path; a space manager is refused outright."}),
    ("admin-platform-analytics-login", "DELETE"): E(
        "AnalyticsLogin", states={"no_login": ["tests/analytics/test_flow_member_login_states.py::test_login_lifecycle_create_conflict_rotate_revoke_missing_and_recreate"], "has_login": ["tests/analytics/test_flow_member_login_states.py::test_login_lifecycle_create_conflict_rotate_revoke_missing_and_recreate"]}, roles=['tests/analytics/test_login_gate_before_ddl.py::test_the_platform_route_is_refused_to_a_space_manager_and_no_role_is_created'], na={"tenancy": "Platform scope has no makerspace id in the path; a space manager is refused outright."}),
    ("admin-platform-analytics-login", "POST"): E(
        "AnalyticsLogin", states={"no_login": ["tests/analytics/test_flow_member_login_states.py::test_login_lifecycle_create_conflict_rotate_revoke_missing_and_recreate", "tests/analytics/test_flow_member_login_states.py::test_a_failed_provisioning_changes_nothing_and_is_a_typed_503"], "has_login": ["tests/analytics/test_flow_member_login_states.py::test_login_lifecycle_create_conflict_rotate_revoke_missing_and_recreate", "tests/analytics/test_flow_member_login_states.py::test_a_failed_provisioning_changes_nothing_and_is_a_typed_503"]}, roles=['tests/analytics/test_login_gate_before_ddl.py::test_the_platform_route_is_refused_to_a_space_manager_and_no_role_is_created'], na={"tenancy": "Platform scope has no makerspace id in the path; a space manager is refused outright."}),
    ("admin-platform-analytics-login-rotate", "POST"): E(
        "AnalyticsLogin", states={"no_login": ["tests/analytics/test_flow_member_login_states.py::test_login_lifecycle_create_conflict_rotate_revoke_missing_and_recreate", "tests/analytics/test_flow_member_login_states.py::test_a_failed_provisioning_changes_nothing_and_is_a_typed_503"], "has_login": ["tests/analytics/test_flow_member_login_states.py::test_login_lifecycle_create_conflict_rotate_revoke_missing_and_recreate", "tests/analytics/test_flow_member_login_states.py::test_a_failed_provisioning_changes_nothing_and_is_a_typed_503"]}, roles=['tests/analytics/test_login_gate_before_ddl.py::test_the_platform_route_is_refused_to_a_space_manager_and_no_role_is_created'], na={"tenancy": "Platform scope has no makerspace id in the path; a space manager is refused outright."}),
    ("admin-platform-grafana-connection", "PATCH"): E(
        "generic",
    ),
    ("admin-platform-grafana-test", "POST"): E(
        "generic",
    ),
    ("admin-platform-grafana-token", "DELETE"): E(
        "generic",
    ),
    ("admin-platform-grafana-token", "POST"): E(
        "generic",
    ),
    ("admin-platform-telemetry", "PATCH"): E(
        "generic",
        states={"live": ["tests/analytics/test_telemetry_isolation.py::test_space_manager_cannot_read_or_write_another_space_or_the_platform", "tests/analytics/test_telemetry_isolation.py::test_superadmin_platform_write_never_touches_a_space"]},
        roles=["tests/analytics/test_telemetry_isolation.py::test_space_manager_cannot_read_or_write_another_space_or_the_platform"],
        tenancy=["tests/analytics/test_telemetry_isolation.py::test_space_manager_cannot_read_or_write_another_space_or_the_platform", "tests/analytics/test_telemetry_isolation.py::test_superadmin_platform_write_never_touches_a_space"],
    ),
    ("command", "analytics_sync"): E(
        "Command",
    ),
}


# GAP-MEMBER2 promotion of its seeded routes (decisions 1150, 1172).
from .member_gap_gmem import apply as _apply_gmem  # noqa: E402

_apply_gmem(EDIT_FLOW_MATRIX)
