"""Edit-flow registry for the `id_programmes` module (decision 1123), promoted by EVT-GAP-CD: every cited node id
is a test that proves the cell; N/A cells carry a reason."""
from tests.flows.matrix_kit import E

EDIT_FLOW_MATRIX = {
    ('admin-id-programme', 'DELETE'): E(
        'generic',
        states={'closed_or_archived': ['tests/l3_local/test_archive_219h.py::test_unused_programme_is_hard_deleted', 'tests/l3_local/test_archive_219h.py::test_used_programme_is_archived_closed_and_keeps_its_cards', 'tests/id_programmes/test_flow_ip_routes.py::test_archive_unarchive_are_idempotent_and_delete_refuses_a_programme_with_issued_cards'], 'live': ['tests/id_programmes/test_flow_ip_routes.py::test_archive_unarchive_are_idempotent_and_delete_refuses_a_programme_with_issued_cards']},
        roles=['tests/id_programmes/test_flow_ip_routes.py::test_programme_routes_role_families_and_tenancy'],
        tenancy=['tests/id_programmes/test_flow_ip_routes.py::test_programme_routes_role_families_and_tenancy'],
    ),
    ('admin-id-programme', 'PATCH'): E(
        'generic',
        states={'closed_or_archived': ['tests/l3_local/test_archive_219h.py::test_used_programme_is_archived_closed_and_keeps_its_cards', 'tests/id_programmes/test_flow_ip_routes.py::test_editing_an_archived_programme_keeps_it_closed_and_refuses_reopening'], 'live': ['tests/l3_local/test_id_programmes.py::test_staff_without_programme_authority_cannot_see_programmes', 'tests/id_programmes/test_flow_ip_routes.py::test_editing_an_archived_programme_keeps_it_closed_and_refuses_reopening']},
        roles=['tests/l3_local/test_id_programmes.py::test_staff_without_programme_authority_cannot_see_programmes', 'tests/id_programmes/test_flow_ip_routes.py::test_programme_routes_role_families_and_tenancy'],
        tenancy=['tests/id_programmes/test_flow_ip_routes.py::test_programme_routes_role_families_and_tenancy'],
    ),
    ('admin-id-programme-approval', 'PUT'): E(
        'generic',
        states={'live': ['tests/l3_gap/test_approval_levels.py::test_programme_level_reads_and_clears_with_inherited_value', 'tests/id_programmes/test_flow_ip_routes.py::test_editing_an_archived_programme_keeps_it_closed_and_refuses_reopening'], 'closed_or_archived': ['tests/id_programmes/test_flow_ip_routes.py::test_editing_an_archived_programme_keeps_it_closed_and_refuses_reopening']},
        roles=['tests/id_programmes/test_flow_ip_routes.py::test_programme_routes_role_families_and_tenancy'],
        tenancy=['tests/id_programmes/test_flow_ip_routes.py::test_programme_routes_role_families_and_tenancy'],
    ),
    ('admin-id-programme-archive', 'POST'): E(
        'generic',
        states={'closed_or_archived': ['tests/l3_local/test_archive_219h.py::test_used_programme_is_archived_closed_and_keeps_its_cards', 'tests/id_programmes/test_flow_ip_routes.py::test_archive_unarchive_are_idempotent_and_delete_refuses_a_programme_with_issued_cards'], 'live': ['tests/id_programmes/test_flow_ip_routes.py::test_archive_unarchive_are_idempotent_and_delete_refuses_a_programme_with_issued_cards']},
        roles=['tests/id_programmes/test_flow_ip_routes.py::test_programme_routes_role_families_and_tenancy'],
        tenancy=['tests/id_programmes/test_flow_ip_routes.py::test_programme_routes_role_families_and_tenancy'],
    ),
    ('admin-id-programme-card', 'DELETE'): E(
        'ProgrammeCard',
        states={'pending': ['tests/id_programmes/test_flow_ip_routes.py::test_card_edit_delete_and_email_by_card_state'], 'approved': ['tests/id_programmes/test_flow_ip_routes.py::test_card_edit_delete_and_email_by_card_state'], 'rejected': ['tests/id_programmes/test_flow_ip_routes.py::test_card_edit_delete_and_email_by_card_state'], 'revoked': ['tests/id_programmes/test_flow_ip_routes.py::test_card_edit_delete_and_email_by_card_state']},
        roles=['tests/id_programmes/test_flow_ip_routes.py::test_programme_card_routes_role_families_and_tenancy'],
        tenancy=['tests/id_programmes/test_flow_ip_routes.py::test_programme_card_routes_role_families_and_tenancy'],
    ),
    ('admin-id-programme-card', 'PATCH'): E(
        'ProgrammeCard',
        states={'pending': ['tests/id_programmes/test_flow_ip_routes.py::test_card_edit_delete_and_email_by_card_state'], 'approved': ['tests/id_programmes/test_flow_ip_routes.py::test_card_edit_delete_and_email_by_card_state'], 'rejected': ['tests/id_programmes/test_flow_ip_routes.py::test_card_edit_delete_and_email_by_card_state'], 'revoked': ['tests/id_programmes/test_flow_ip_routes.py::test_card_edit_delete_and_email_by_card_state']},
        roles=['tests/id_programmes/test_flow_ip_routes.py::test_programme_card_routes_role_families_and_tenancy'],
        tenancy=['tests/id_programmes/test_flow_ip_routes.py::test_programme_card_routes_role_families_and_tenancy'],
    ),
    ('admin-id-programme-card-email', 'POST'): E(
        'ProgrammeCard',
        states={'pending': ['tests/id_programmes/test_flow_ip_routes.py::test_card_edit_delete_and_email_by_card_state'], 'approved': ['tests/id_programmes/test_flow_ip_routes.py::test_card_edit_delete_and_email_by_card_state'], 'rejected': ['tests/id_programmes/test_flow_ip_routes.py::test_card_edit_delete_and_email_by_card_state'], 'revoked': ['tests/id_programmes/test_flow_ip_routes.py::test_card_edit_delete_and_email_by_card_state']},
        roles=['tests/id_programmes/test_flow_ip_routes.py::test_programme_card_routes_role_families_and_tenancy'],
        tenancy=['tests/id_programmes/test_flow_ip_routes.py::test_programme_card_routes_role_families_and_tenancy'],
    ),
    ('admin-id-programme-card-erase', 'POST'): E(
        'ProgrammeCard',
        states={state: ['tests/card_designs/test_programme_card_staff_erase.py::test_an_imported_card_is_blanked_and_revoked'] for state in ('pending', 'approved', 'rejected', 'revoked')},
        roles=['tests/card_designs/test_programme_card_staff_erase.py::test_a_linked_card_another_space_and_a_superadmin_without_a_window_are_refused'],
        tenancy=['tests/card_designs/test_programme_card_staff_erase.py::test_a_linked_card_another_space_and_a_superadmin_without_a_window_are_refused'],
    ),
    ('admin-id-programme-card-job-preview', 'POST'): E(
        'generic',
        states={'live': ['tests/idcards_best/test_cards_best.py::test_programme_sheet_preview_route_needs_the_capability', 'tests/id_programmes/test_flow_ip_routes.py::test_staff_can_add_import_and_decide_cards_in_a_live_and_in_an_archived_programme'], 'closed_or_archived': ['tests/id_programmes/test_flow_ip_routes.py::test_staff_can_add_import_and_decide_cards_in_a_live_and_in_an_archived_programme']},
        roles=['tests/idcards_best/test_cards_best.py::test_programme_sheet_preview_route_needs_the_capability', 'tests/id_programmes/test_flow_ip_routes.py::test_programme_routes_role_families_and_tenancy'],
        tenancy=['tests/id_programmes/test_flow_ip_routes.py::test_programme_routes_role_families_and_tenancy'],
    ),
    ('admin-id-programme-card-jobs', 'POST'): E(
        'generic',
        states={'live': ['tests/id_programmes/test_flow_ip_routes.py::test_a_card_job_queues_for_approved_cards_of_a_live_and_an_archived_programme'], 'closed_or_archived': ['tests/id_programmes/test_flow_ip_routes.py::test_a_card_job_queues_for_approved_cards_of_a_live_and_an_archived_programme']},
        roles=['tests/id_programmes/test_flow_ip_routes.py::test_programme_routes_role_families_and_tenancy'],
        tenancy=['tests/id_programmes/test_flow_ip_routes.py::test_programme_routes_role_families_and_tenancy'],
    ),
    ('admin-id-programme-card-photo-request', 'POST'): E(
        'ProgrammeCard',
        states={'pending': ['tests/id_programmes/test_flow_ip_routes.py::test_card_edit_delete_and_email_by_card_state'], 'approved': ['tests/id_programmes/test_flow_ip_routes.py::test_card_edit_delete_and_email_by_card_state'], 'rejected': ['tests/id_programmes/test_flow_ip_routes.py::test_card_edit_delete_and_email_by_card_state'], 'revoked': ['tests/id_programmes/test_flow_ip_routes.py::test_card_edit_delete_and_email_by_card_state']},
        roles=['tests/id_programmes/test_flow_ip_routes.py::test_programme_card_routes_role_families_and_tenancy'],
        tenancy=['tests/id_programmes/test_flow_ip_routes.py::test_programme_card_routes_role_families_and_tenancy'],
    ),
    ('admin-id-programme-cards', 'POST'): E(
        'generic',
        states={'live': ['tests/id_programmes/test_flow_ip_routes.py::test_staff_can_add_import_and_decide_cards_in_a_live_and_in_an_archived_programme'], 'closed_or_archived': ['tests/id_programmes/test_flow_ip_routes.py::test_staff_can_add_import_and_decide_cards_in_a_live_and_in_an_archived_programme']},
        roles=['tests/id_programmes/test_flow_ip_routes.py::test_programme_routes_role_families_and_tenancy'],
        tenancy=['tests/id_programmes/test_flow_ip_routes.py::test_programme_routes_role_families_and_tenancy'],
    ),
    ('admin-id-programme-decide', 'POST'): E(
        'generic',
        states={'live': ['tests/id_programmes/test_flow_ip_routes.py::test_staff_can_add_import_and_decide_cards_in_a_live_and_in_an_archived_programme'], 'closed_or_archived': ['tests/id_programmes/test_flow_ip_routes.py::test_staff_can_add_import_and_decide_cards_in_a_live_and_in_an_archived_programme']},
        roles=['tests/id_programmes/test_flow_ip_routes.py::test_programme_routes_role_families_and_tenancy'],
        tenancy=['tests/id_programmes/test_flow_ip_routes.py::test_programme_routes_role_families_and_tenancy'],
    ),
    ('admin-id-programme-import', 'POST'): E(
        'generic',
        states={'live': ['tests/admin_api/test_sheet_import_views.py::test_programme_import_from_a_sheet', 'tests/id_programmes/test_flow_ip_routes.py::test_staff_can_add_import_and_decide_cards_in_a_live_and_in_an_archived_programme'], 'closed_or_archived': ['tests/id_programmes/test_flow_ip_routes.py::test_staff_can_add_import_and_decide_cards_in_a_live_and_in_an_archived_programme']},
        roles=['tests/id_programmes/test_flow_ip_routes.py::test_programme_routes_role_families_and_tenancy'],
        tenancy=['tests/id_programmes/test_flow_ip_routes.py::test_programme_routes_role_families_and_tenancy'],
    ),
    ('admin-id-programme-import-preview', 'POST'): E(
        'generic',
        states={'live': ['tests/admin_api/test_sheet_import_views.py::test_programme_import_from_a_sheet', 'tests/admin_api/test_sheet_import_views.py::test_programme_sheet_over_the_row_cap_is_too_large', 'tests/admin_api/test_sheet_import_views.py::test_programme_sheet_source_is_404_while_its_switch_is_off', 'tests/id_programmes/test_flow_ip_routes.py::test_staff_can_add_import_and_decide_cards_in_a_live_and_in_an_archived_programme'], 'closed_or_archived': ['tests/id_programmes/test_flow_ip_routes.py::test_staff_can_add_import_and_decide_cards_in_a_live_and_in_an_archived_programme']},
        roles=['tests/id_programmes/test_flow_ip_routes.py::test_programme_routes_role_families_and_tenancy'],
        tenancy=['tests/admin_api/test_sheet_import_views.py::test_programme_sheet_source_is_404_while_its_switch_is_off', 'tests/id_programmes/test_flow_ip_routes.py::test_programme_routes_role_families_and_tenancy'],
    ),
    ('admin-id-programme-unarchive', 'POST'): E(
        'generic',
        states={'closed_or_archived': ['tests/l3_local/test_archive_219h.py::test_used_programme_is_archived_closed_and_keeps_its_cards', 'tests/id_programmes/test_flow_ip_routes.py::test_archive_unarchive_are_idempotent_and_delete_refuses_a_programme_with_issued_cards'], 'live': ['tests/id_programmes/test_flow_ip_routes.py::test_archive_unarchive_are_idempotent_and_delete_refuses_a_programme_with_issued_cards']},
        roles=['tests/id_programmes/test_flow_ip_routes.py::test_programme_routes_role_families_and_tenancy'],
        tenancy=['tests/id_programmes/test_flow_ip_routes.py::test_programme_routes_role_families_and_tenancy'],
    ),
    ('admin-organization-id-programmes', 'POST'): E(
        'generic',
        states={'live': ['tests/id_programmes/test_flow_ip_routes.py::test_creating_a_programme_needs_the_host_space_action_and_a_foreign_space_looks_missing'], 'closed_or_archived': ['tests/id_programmes/test_flow_ip_routes.py::test_creating_a_programme_needs_the_host_space_action_and_a_foreign_space_looks_missing']},
        roles=['tests/id_programmes/test_flow_ip_routes.py::test_creating_a_programme_needs_the_host_space_action_and_a_foreign_space_looks_missing'],
        tenancy=['tests/id_programmes/test_flow_ip_routes.py::test_creating_a_programme_needs_the_host_space_action_and_a_foreign_space_looks_missing'],
    ),
    ('command', 'rebuild_programme_email_digests'): E(
        'Command',
        states={'run': ['tests/card_designs/test_flow_cd_commands.py::test_rebuild_programme_email_digests_repairs_wrong_digests_and_a_rerun_changes_nothing'], 'rerun_idempotent': ['tests/card_designs/test_flow_cd_commands.py::test_rebuild_programme_email_digests_repairs_wrong_digests_and_a_rerun_changes_nothing']},
        na={'roles': 'Operator shell command run after a tenant move: no request actor, authority is shell access.', 'tenancy': "Deployment-wide by design: digests are keyed per deployment, so every tenant's rows are rewritten together."},
    ),
    ('member-id-programme-invite-accept', 'POST'): E(
        'generic',
        states={'live': ['tests/id_programmes/test_flow_ip_public.py::test_invite_accept_links_only_the_exact_verified_account_and_hides_everything_else'], 'closed_or_archived': ['tests/id_programmes/test_flow_ip_public.py::test_invite_accept_works_for_an_archived_programme_and_is_inert_when_the_feature_is_off']},
        roles=['tests/id_programmes/test_flow_ip_public.py::test_invite_accept_links_only_the_exact_verified_account_and_hides_everything_else'],
        tenancy=['tests/id_programmes/test_flow_ip_public.py::test_invite_accept_links_only_the_exact_verified_account_and_hides_everything_else'],
    ),
    ('public-id-programme-join', 'POST'): E(
        'generic',
        states={'live': ['tests/l3_local/test_id_programmes.py::test_join_numbering_and_verify'], 'closed_or_archived': ['tests/id_programmes/test_flow_ip_public.py::test_join_by_programme_state_and_caller']},
        roles=['tests/id_programmes/test_flow_ip_public.py::test_join_by_programme_state_and_caller'],
        tenancy=['tests/id_programmes/test_flow_ip_public.py::test_join_by_programme_state_and_caller'],
    ),
    ('public-id-programme-join-photo', 'POST'): E(
        'generic',
        states={'live': ['tests/id_programmes/test_flow_ip_public.py::test_join_photo_presign_by_programme_state_and_photo_mode'], 'closed_or_archived': ['tests/id_programmes/test_flow_ip_public.py::test_join_photo_presign_by_programme_state_and_photo_mode']},
        roles=['tests/id_programmes/test_flow_ip_public.py::test_join_photo_presign_by_programme_state_and_photo_mode'],
        tenancy=['tests/id_programmes/test_flow_ip_public.py::test_join_photo_presign_by_programme_state_and_photo_mode'],
    ),
}
