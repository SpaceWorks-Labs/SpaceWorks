"""Edit-flow registry for the `space_controls` module (decision 1123). GENERATED-SEED: promote `seen` evidence
into `states`/`roles`/`tenancy` as the FLOW lane reviews it; missing states count as uncovered."""
from tests.flows.matrix_kit import E

EDIT_FLOW_MATRIX = {
    ("admin-platform-announcement-cancel", "POST"): E(
        "generic",
        states={"live": ["tests/r2_superadmin_local/test_space_states_gmach3.py::test_announcement_cancel_live_cancels_and_a_second_cancel_is_refused"], "closed_or_archived": ["tests/r2_superadmin_local/test_space_states_gmach3.py::test_announcement_cancel_live_cancels_and_a_second_cancel_is_refused"]},
        na={"tenancy": "platform-wide object with no makerspace owner, behind a superadmin-only gate: a space actor is refused at the gate whatever the id"},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-platform-announcement-cancel-POST]"],
    ),
    ("admin-platform-announcements", "POST"): E(
        "generic",
        states={"live": ["tests/r2_superadmin_local/test_announcements.py::test_all_spaces_reaches_every_staff_member_but_not_members_by_default", "tests/r2_superadmin_local/test_announcements.py::test_email_goes_once_to_the_targeted_space_managers", "tests/r2_superadmin_local/test_announcements.py::test_notices_name_only_the_viewers_own_spaces"], "closed_or_archived": ["tests/r2_superadmin_local/test_announcements.py::test_schedule_window_and_cancel"]},
        na={"tenancy": "platform-wide object with no makerspace owner, behind a superadmin-only gate: a space actor is refused at the gate whatever the id"},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-platform-announcements-POST]"],
    ),
    ("admin-platform-hosting-request-approve", "POST"): E(
        "generic",
        states={"live": ["tests/r2_superadmin_local/test_space_states_gmach3.py::test_hosting_request_review_live_moves_the_row_and_a_decided_row_is_refused"], "closed_or_archived": ["tests/r2_superadmin_local/test_space_states_gmach3.py::test_hosting_request_review_live_moves_the_row_and_a_decided_row_is_refused"]},
        na={"tenancy": "platform-wide object with no makerspace owner, behind a superadmin-only gate: a space actor is refused at the gate whatever the id"},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-platform-hosting-request-approve-POST]"],
    ),
    ("admin-platform-hosting-request-changes", "POST"): E(
        "generic",
        states={"live": ["tests/r2_superadmin_local/test_space_states_gmach3.py::test_hosting_request_review_live_moves_the_row_and_a_decided_row_is_refused"], "closed_or_archived": ["tests/r2_superadmin_local/test_space_states_gmach3.py::test_hosting_request_review_live_moves_the_row_and_a_decided_row_is_refused"]},
        na={"tenancy": "platform-wide object with no makerspace owner, behind a superadmin-only gate: a space actor is refused at the gate whatever the id"},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-platform-hosting-request-changes-POST]"],
    ),
    ("admin-platform-hosting-request-reject", "POST"): E(
        "generic",
        states={"live": ["tests/r2_superadmin_local/test_space_states_gmach3.py::test_hosting_request_review_live_moves_the_row_and_a_decided_row_is_refused"], "closed_or_archived": ["tests/r2_superadmin_local/test_space_states_gmach3.py::test_hosting_request_review_live_moves_the_row_and_a_decided_row_is_refused"]},
        na={"tenancy": "platform-wide object with no makerspace owner, behind a superadmin-only gate: a space actor is refused at the gate whatever the id"},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-platform-hosting-request-reject-POST]"],
    ),
    ("admin-space-archive", "POST"): E(
        "generic",
        states={"live": ["tests/r2_superadmin_local/test_space_states_gmach3.py::test_archive_live_archives_and_a_second_archive_is_refused", "tests/r2_superadmin_local/test_space_states_gmach3.py::test_archive_of_a_paused_space_ends_the_pause_in_the_same_step"], "closed_or_archived": ["tests/r2_superadmin_local/test_space_states_gmach3.py::test_archive_live_archives_and_a_second_archive_is_refused", "tests/r2_superadmin_local/test_space_states_gmach3.py::test_archive_of_a_paused_space_ends_the_pause_in_the_same_step"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-space-archive-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_upkeep_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_upkeep_route"],
    ),
    ("admin-space-purge", "POST"): E(
        "generic",
        states={"live": ["tests/r2_superadmin_local/test_space_states_gmach3.py::test_purge_live_deletes_an_archived_space_and_an_active_one_is_refused"], "closed_or_archived": ["tests/r2_superadmin_local/test_space_states_gmach3.py::test_purge_live_deletes_an_archived_space_and_an_active_one_is_refused", "tests/makerspaces/test_flow_audit_platform_purge_money.py::test_a_pending_debt_refuses_the_purge_with_a_typed_409_naming_the_amount"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-space-purge-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_upkeep_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_upkeep_route"],
    ),
    ("admin-space-read-only", "POST"): E(
        "generic",
        states={"live": ["tests/r2_superadmin_local/test_space_states_gmach3.py::test_read_only_live_turns_it_on_and_refuses_a_repeat"], "closed_or_archived": ["tests/r2_superadmin_local/test_space_states_gmach3.py::test_read_only_refuses_an_archived_space", "tests/r2_superadmin_local/test_space_states_gmach3.py::test_read_only_live_turns_it_on_and_refuses_a_repeat"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-space-read-only-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_upkeep_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_upkeep_route"],
    ),
    ("admin-space-read-only-lift", "POST"): E(
        "generic",
        states={"live": ["tests/r2_superadmin_local/test_space_states_gmach3.py::test_read_only_lift_live_ends_it_and_a_second_lift_is_refused"], "closed_or_archived": ["tests/r2_superadmin_local/test_space_states_gmach3.py::test_read_only_lift_live_ends_it_and_a_second_lift_is_refused"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-space-read-only-lift-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_upkeep_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_upkeep_route"],
    ),
    ("admin-space-schedule", "POST"): E(
        "generic",
        states={"live": ["tests/r4_local/test_space_controls_hardening.py::test_schedule_needs_the_typed_slug", "tests/r2_superadmin_local/test_space_states_gmach3.py::test_schedule_live_sets_an_archive_moment_and_refuses_a_second_schedule"], "closed_or_archived": ["tests/r2_superadmin_local/test_space_states_gmach3.py::test_schedule_on_an_archived_space_takes_only_a_purge_and_refuses_an_archive_moment", "tests/r2_superadmin_local/test_space_states_gmach3.py::test_schedule_live_sets_an_archive_moment_and_refuses_a_second_schedule"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-space-schedule-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_upkeep_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_upkeep_route"],
    ),
    ("admin-space-schedule-cancel", "POST"): E(
        "generic",
        states={"live": ["tests/r2_superadmin_local/test_space_states_gmach3.py::test_schedule_cancel_live_clears_it_and_with_none_is_refused"], "closed_or_archived": ["tests/r2_superadmin_local/test_space_states_gmach3.py::test_schedule_cancel_live_clears_it_and_with_none_is_refused"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-space-schedule-cancel-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_upkeep_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_upkeep_route"],
    ),
    ("admin-space-suspend", "POST"): E(
        "generic",
        states={"live": ["tests/r2_superadmin_local/test_suspend_refuses_every_surface.py::test_suspend_needs_superadmin_reauth_and_a_reason", "tests/r2_superadmin_local/test_space_states_gmach3.py::test_suspend_live_pauses_the_space_and_audits_once"], "closed_or_archived": ["tests/r2_superadmin_local/test_space_states_gmach3.py::test_suspend_refuses_an_archived_and_an_already_paused_space"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-space-suspend-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_upkeep_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_upkeep_route"],
    ),
    ("admin-space-transfer-ownership", "POST"): E(
        "generic",
        states={"live": ["tests/r2_superadmin_local/test_transfer_ownership.py::test_refusals", "tests/r2_superadmin_local/test_space_states_gmach3.py::test_transfer_ownership_live_promotes_and_an_archived_space_is_refused"], "closed_or_archived": ["tests/r2_superadmin_local/test_space_states_gmach3.py::test_transfer_ownership_live_promotes_and_an_archived_space_is_refused"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-space-transfer-ownership-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_upkeep_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_upkeep_route"],
    ),
    ("admin-space-unarchive", "POST"): E(
        "generic",
        states={"live": ["tests/r2_superadmin_local/test_space_states_gmach3.py::test_unarchive_live_restores_and_an_active_space_is_refused"], "closed_or_archived": ["tests/r2_superadmin_local/test_space_states_gmach3.py::test_unarchive_live_restores_and_an_active_space_is_refused"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-space-unarchive-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_upkeep_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_upkeep_route"],
    ),
    ("admin-space-unsuspend", "POST"): E(
        "generic",
        states={"live": ["tests/r2_superadmin_local/test_space_states_gmach3.py::test_unsuspend_live_restores_the_space_and_a_second_unblock_is_refused"], "closed_or_archived": ["tests/r2_superadmin_local/test_space_states_gmach3.py::test_unsuspend_live_restores_the_space_and_a_second_unblock_is_refused"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-space-unsuspend-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_upkeep_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_upkeep_route"],
    ),
    ("control-action", "space_controls.platformannouncement.cancel_announcements"): E(
        "AdminAction",
        states={"allowed_rows": ["tests/r2_superadmin_local/test_space_states_gmach3.py::test_cancel_announcements_admin_action_cancels_live_rows_and_reports_cancelled_ones"], "refused_rows": ["tests/r2_superadmin_local/test_space_states_gmach3.py::test_cancel_announcements_admin_action_cancels_live_rows_and_reports_cancelled_ones"]},
        na={"tenancy": "platform-wide object with no makerspace owner, behind a superadmin-only gate: a space actor is refused at the gate whatever the id"},
    ),
}
