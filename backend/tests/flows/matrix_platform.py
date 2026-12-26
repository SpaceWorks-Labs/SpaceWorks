"""FLOW-PLATFORM (decisions 1120/1123/1132): backup, tenant_migration, encryption, data_export, audit, RLS, hosting_requests.

The managed_hosting routes live in `matrix_money.py` (FLOW-MONEY seeded the keys; one owner per key); FLOW-PLATFORM
filled their evidence there. Where a route's states are the status values of a model (hosting request, invoice,
archive, restore stage, self-host move, export job) the registry lists EVERY status against the parametrised test
that runs the route from each one, so a new status becomes a new gap automatically.

Evidence pattern for the superadmin-only platform surfaces: role proof = the role-family tests (every built-in
role, anonymous, a member), tenancy = `na` with the reason (no tenant id, or the superadmin is global by design).
"""
from __future__ import annotations

from .matrix_kit import E
from .states import object_states

_BK = "tests/backup/"
_TM = "tests/tenant_migration/"
_HR = "tests/hosting_requests/"
_ROLES = "tests/r2_superadmin_local/test_flow_audit_platform_roles.py::"
_API = _BK + "test_flow_audit_platform_api_states.py::"
_CTL = _BK + "test_flow_audit_platform_control_gate.py::"
_CMD = _BK + "test_flow_audit_platform_commands.py::"
_HRS = _HR + "test_flow_audit_platform_states.py::"
_MOVE = _TM + "test_flow_audit_platform_selfhost_move.py::"
_ADM = _TM + "test_flow_audit_platform_admission_states.py::"
_KEYS = "tests/encryption/test_flow_audit_platform_key_routes.py::"
_D = _BK + "test_flow_audit_platform_destinations.py::"
_R = _BK + "test_flow_audit_platform_restore.py::"
_OS = _BK + "test_offsite_surfaces.py::"
_OD = _BK + "test_offsite_destinations.py::"

PLAT = [_ROLES + "test_no_built_in_role_reaches_a_platform_only_write",
        _ROLES + "test_anonymous_is_refused_on_every_platform_only_write",
        _ROLES + "test_a_member_is_refused_on_every_platform_only_write"]
BK_ROLES = [_BK + "test_backup_role_conditions_246.py::test_no_built_in_role_reaches_a_backup_or_restore_route",
            _BK + "test_backup_role_conditions_246.py::test_anonymous_is_refused_on_every_backup_route", *PLAT]
TM_ROLES = [_TM + "test_tenant_migration_role_conditions_246.py::test_no_built_in_role_reaches_a_tenant_migration_route",
            _TM + "test_tenant_migration_role_conditions_246.py::test_anonymous_is_refused_on_every_tenant_migration_route"]
SPACE_TENANCY = [_ROLES + "test_a_foreign_space_id_answers_exactly_like_an_unknown_one"]
GATE = [_CTL + "test_anonymous_callers_never_reach_a_platform_control_page",
        _CTL + "test_a_non_superuser_never_reaches_a_platform_control_page_and_a_post_changes_nothing"]

NO_TENANT = {"tenancy": "Deployment-level object managed by the platform superadmin; there is no tenant id in the path."}
GLOBAL_SUPER = {"tenancy": "The platform superadmin addresses any space by design; every other actor is refused on every id by the role family."}
PUBLIC = {"roles": "Public route: the single-use token or the form itself is the gate; there is no role.",
          "tenancy": "Public route: the token resolves the one row; there is no tenant id to swap."}
NEW_ROW = "Creates a new row; there is no earlier object state to refuse."
HOST_CMD = {"roles": "Host-side operator command (shell access is the gate); there is no HTTP role.",
            "tenancy": "Host-side operator command; it is not addressed by a tenant id."}


def _all(obj, *nodes):
    """Every state of ``obj`` is run by the same parametrised test node(s)."""
    return {state: list(nodes) for state in object_states(obj)}


def _cmd(run, rerun, roles=None, na=None):
    return E("Command", states={"run": run, "rerun_idempotent": rerun}, na=na or HOST_CMD, roles=roles)


EDIT_FLOW_MATRIX = {
    # ---------------------------------------------------------------- audit
    ("admin-audit-verifications", "POST"): E(
        "generic",
        states={"live": ["tests/test_audit_verification_api.py::test_post_is_202_with_status_url_and_records_an_audit_row",
                         "tests/test_audit_verification_api.py::test_same_filters_deduplicate_and_different_filters_are_busy"],
                "closed_or_archived": ["tests/test_audit_verification_api.py::test_archived_makerspaces_are_404_for_a_superadmin",
                                       "tests/test_audit_verification_api.py::test_a_stale_active_run_is_timed_out_before_admission"]},
        roles=["tests/test_audit_verification_api.py::test_only_a_reader_of_the_whole_space_may_use_checks"],
        tenancy=SPACE_TENANCY),
    ("command", "provision_audit_mac_keys"): _cmd(
        ["tests/audit/test_operator_commands_cx6.py::test_global_and_all_provisioning_keep_existing_keys"],
        ["tests/audit/test_operator_commands_cx6.py::test_provision_deduplicates_explicit_scope_ids_and_is_idempotent"]),
    ("command", "rotate_audit_signing_key"): _cmd(
        ["tests/test_audit_signing_key_rotation_command_recovery.py::test_command_emits_started_and_completed_with_bound_head"],
        ["tests/audit/test_operator_commands_cx6.py::test_dry_run_reports_only_public_scope_facts_without_creating_a_rotation",
         "tests/audit/test_operator_commands_cx6.py::test_abort_without_pending_rotation_is_an_exact_refusal"],
        roles=["tests/test_audit_signing_key_rotation_command_recovery.py::test_command_refuses_actor_who_is_not_an_active_superuser"],
        na={"tenancy": HOST_CMD["tenancy"]}),
    ("command", "verify_audit_log"): _cmd(
        ["tests/audit/test_verify_commands.py::TestVerifyAuditLog::test_a_clean_log_reports_row_and_batch_counts"],
        ["tests/audit/test_verify_commands.py::TestVerifyAuditLog::test_a_failure_names_its_class_location_and_detail"]),
    ("command", "verify_audit_macs"): _cmd(
        ["tests/audit/test_verify_commands.py::TestVerifyAuditMacsOutcome::test_a_tampered_row_fails_with_its_id"],
        ["tests/audit/test_verify_commands.py::TestVerifyAuditMacsOutcome::test_clean_rows_are_reported_as_attested_with_a_success_line"]),

    # --------------------------------------------------------------- backup
    ("admin-backup-archive-rehydrate", "POST"): E(
        "generic",
        states={"live": [_OS + "test_rehydration_api_dispatches_an_admitted_request_and_audits_user"],
                "closed_or_archived": [_OD + "test_rehydrate_api_refuses_without_a_verified_copy",
                                       _BK + "test_offsite_rehydration.py::test_expired_archive_is_refused_even_when_an_offsite_copy_survives"]},
        na=NO_TENANT, roles=[*BK_ROLES, _BK + "test_offsite_reauth_220e.py::test_destructive_offsite_actions_need_a_recent_reauthentication"]),
    ("admin-backup-destination-probe", "POST"): E(
        "generic",
        states={"live": [_OD + "test_probe_reports_success_and_failure_codes"],
                "closed_or_archived": [_OS + "test_retired_destinations_cannot_be_reenabled_or_tested_and_keep_the_journal"]},
        na=NO_TENANT, roles=[_OS + "test_every_destination_surface_refuses_non_superadmins", *PLAT]),
    ("admin-backup-destination-push", "POST"): E(
        "generic",
        states={"live": [_OS + "test_manual_push_reports_dispatch_failure_and_audits_the_request"],
                "closed_or_archived": [_OD + "test_retire_wipes_credentials_and_stops_pushing"]},
        na=NO_TENANT, roles=[_OS + "test_every_destination_surface_refuses_non_superadmins", *PLAT]),
    ("admin-backup-destination-retire", "POST"): E(
        "generic",
        states={"live": [_OD + "test_retire_wipes_credentials_and_stops_pushing"],
                "closed_or_archived": [_OS + "test_retired_destinations_cannot_be_reenabled_or_tested_and_keep_the_journal"]},
        na=NO_TENANT, roles=[_OS + "test_every_destination_surface_refuses_non_superadmins", *PLAT]),
    ("admin-backup-destinations", "POST"): E(
        "generic", states={"live": [_OD + "test_destination_api_stores_credentials_encrypted_and_never_returns_them"]},
        na={"closed_or_archived": NEW_ROW, **NO_TENANT},
        roles=[_OD + "test_destination_api_is_superadmin_only_and_requires_credentials", *PLAT]),
    ("admin-backup-download-url", "POST"): E(
        "BackupArchive",
        states=_all("BackupArchive", _API + "test_a_download_url_is_issued_only_for_an_available_unexpired_archive",
                    _API + "test_an_expired_archive_keeps_its_download_url_only_while_no_newer_one_replaces_it"),
        na=NO_TENANT, roles=BK_ROLES),
    ("admin-deployment-backups", "POST"): E(
        "generic",
        states={"live": [_BK + "test_archive_api.py::test_deployment_archive_is_superadmin_only"]},
        na={"closed_or_archived": NEW_ROW + " A dispatch failure is the refused case.", **NO_TENANT},
        roles=BK_ROLES),
    ("admin-makerspace-backups", "POST"): E(
        "generic",
        states={"live": [_BK + "test_archive_api.py::test_makerspace_archives_are_superadmin_only"],
                "closed_or_archived": [_API + "test_a_space_backup_is_404_for_an_unknown_space_and_allowed_for_an_archived_one"]},
        roles=BK_ROLES, tenancy=[_BK + "test_backup_role_conditions_246.py::test_another_spaces_manager_is_refused_even_for_their_own_spaces_backups", *SPACE_TENANCY]),
    ("admin-makerspace-restores", "POST"): E(
        "generic",
        states={"live": [_BK + "test_space_restore_flow.py::test_restore_round_trip_keeps_audit_money_and_notifies"],
                "closed_or_archived": [_BK + "test_space_restore_flow.py::test_live_drift_after_preview_refuses_and_changes_nothing",
                                       _BK + "test_space_restore_flow.py::test_cross_space_reference_to_a_removed_row_blocks_the_restore"]},
        roles=[_BK + "test_space_restore_flow.py::test_restore_api_is_superadmin_only_and_confirm_needs_reauth", *BK_ROLES],
        tenancy=SPACE_TENANCY),
    ("admin-platform-backup-settings", "PATCH"): E(
        "generic",
        states={s: [_API + "test_backup_settings_change_is_audited_and_a_bad_value_changes_nothing"]
                for s in ("live", "closed_or_archived")},
        na=NO_TENANT, roles=BK_ROLES),
    ("admin-platform-restore-drill-settings", "PATCH"): E(
        "generic",
        states={s: [_API + "test_drill_settings_are_bounded_audited_and_need_a_recent_reauthentication"]
                for s in ("live", "closed_or_archived")},
        na=NO_TENANT, roles=PLAT),
    ("admin-platform-restore-drills", "POST"): E(
        "generic",
        states={"live": [_API + "test_a_drill_needs_the_restore_identity_a_known_space_and_a_restorable_archive",
                         _BK + "test_restore_drill.py::test_a_drill_rebuilds_the_archive_in_an_isolated_database_and_leaves_nothing"],
                "closed_or_archived": [_API + "test_a_drill_needs_the_restore_identity_a_known_space_and_a_restorable_archive",
                                       _BK + "test_restore_drill.py::test_a_failed_drill_is_reported_and_tells_the_superadmin"]},
        roles=PLAT, tenancy=[_API + "test_a_drill_needs_the_restore_identity_a_known_space_and_a_restorable_archive"]),
    ("admin-restore-decision", "POST"): E(
        "RestoreOperation",
        states=_all("RestoreOperation", _API + "test_a_restore_decision_is_taken_only_while_quiesced"),
        na=NO_TENANT, roles=BK_ROLES),
    ("admin-restore-operations", "POST"): E(
        "BackupArchive",
        states=_all("BackupArchive", _API + "test_a_deployment_restore_is_requested_only_from_an_available_archive"),
        na=NO_TENANT, roles=BK_ROLES),
    ("backup-recovery-state", "POST"): E(
        "generic",
        states={"live": [_BK + "test_recovery.py::test_only_durable_recovery_principal_can_authenticate_and_acknowledge"],
                "closed_or_archived": [_BK + "test_recovery.py::test_quarantine_kills_restored_device_authority_even_after_acknowledgement"]},
        na=NO_TENANT, roles=[_BK + "test_recovery.py::test_recovery_state_is_limited_to_superadmin_or_recovery_principal", *PLAT]),
    ("backup_backuparchive_notice", "*"): E(
        "BackupArchive", states=_all("BackupArchive", _API + "test_a_download_url_is_issued_only_for_an_available_unexpired_archive"),
        na=NO_TENANT, roles=GATE),
    ("backup_backupkeyfingerprint_keys", "*"): E(
        "generic",
        states={"live": [_BK + "test_platform_key_rotation.py::test_rotation_retires_the_old_key_reencrypts_and_refuses_reuse",
                         _CTL + "test_the_superuser_is_not_refused_on_the_platform_control_pages"],
                "closed_or_archived": [_BK + "test_platform_key_rotation.py::test_purge_deletes_the_bytes_and_a_non_superadmin_cannot_rotate"]},
        na=NO_TENANT, roles=GATE),
    ("backup_platformbackupsettings_console", "*"): E(
        "generic",
        states={"live": [_CTL + "test_the_superuser_is_not_refused_on_the_platform_control_pages"],
                "closed_or_archived": [_CTL + "test_a_non_superuser_never_reaches_a_platform_control_page_and_a_post_changes_nothing"]},
        na=NO_TENANT, roles=GATE),
    ("makerspaces_makerspace_backup", "*"): E(
        "generic",
        states={"live": [_CTL + "test_the_superuser_is_not_refused_on_the_platform_control_pages"],
                "closed_or_archived": [_CTL + "test_a_non_superuser_never_reaches_a_platform_control_page_and_a_post_changes_nothing"]},
        roles=GATE, tenancy=SPACE_TENANCY),
    ("makerspaces_makerspace_space_restore", "*"): E(
        "generic",
        states={"live": [_BK + "test_space_restore_flow.py::test_restore_round_trip_keeps_audit_money_and_notifies"],
                "closed_or_archived": [_R + "test_abort_is_refused_once_applying_or_finished",
                                       _R + "test_confirm_only_from_preview_ready"]},
        roles=GATE, tenancy=SPACE_TENANCY),
    ("control-action", "backup.backupdestination.retire_destinations"): E(
        "AdminAction",
        states={"allowed_rows": [_BK + "test_offsite_control.py::test_control_test_and_retire_actions_use_audited_lifecycle_services"],
                "refused_rows": [_OS + "test_retired_destinations_cannot_be_reenabled_or_tested_and_keep_the_journal"]},
        na=NO_TENANT, roles=[_BK + "test_offsite_control.py::test_control_destination_is_superadmin_only_and_journal_is_read_only"]),
    ("control-action", "backup.backupdestination.test_destinations"): E(
        "AdminAction",
        states={"allowed_rows": [_BK + "test_offsite_control.py::test_control_test_and_retire_actions_use_audited_lifecycle_services"],
                "refused_rows": [_OS + "test_retired_destinations_cannot_be_reenabled_or_tested_and_keep_the_journal"]},
        na=NO_TENANT, roles=[_BK + "test_offsite_control.py::test_control_destination_is_superadmin_only_and_journal_is_read_only"]),
    ("command", "backup_control"): _cmd(
        [_BK + "test_archive_manifest_v3.py::test_v2_and_v3_preflight_accept_valid_content_ledgers"],
        [_BK + "test_archive_manifest_v3.py::test_v3_preflight_refuses_missing_content_ledger",
         _BK + "test_archive_digests.py::test_export_archive_removes_output_when_stored_digest_does_not_match"]),
    ("command", "backup_keys"): _cmd(
        [_BK + "test_platform_key_rotation.py::test_rotation_retires_the_old_key_reencrypts_and_refuses_reuse"],
        [_CMD + "test_backup_keys_status_is_read_only_and_rerun_identical_while_a_write_needs_the_superadmin"],
        roles=[_CMD + "test_backup_keys_status_is_read_only_and_rerun_identical_while_a_write_needs_the_superadmin",
               _BK + "test_platform_key_rotation.py::test_purge_deletes_the_bytes_and_a_non_superadmin_cannot_rotate"],
        na={"tenancy": HOST_CMD["tenancy"]}),
    ("command", "backup_preflight"): _cmd(
        [_CMD + "test_backup_preflight_blocks_a_restore_blocking_mismatch_and_only_warns_on_the_rest"],
        [_CMD + "test_backup_preflight_blocks_a_restore_blocking_mismatch_and_only_warns_on_the_rest"]),
    ("command", "extract_space_restore_point"): _cmd(
        [_BK + "test_space_extract.py::test_extracted_point_restores_through_the_ordinary_flow"],
        [_BK + "test_space_extract.py::test_unsafe_or_wrong_input_is_refused_before_anything_is_written"],
        roles=[_BK + "test_space_extract.py::test_only_a_platform_superadmin_may_extract"], na={"tenancy": HOST_CMD["tenancy"]}),
    ("command", "fetch_offsite_archive"): _cmd(
        [_BK + "test_offsite_fetch.py::test_fetch_with_a_credentials_file_writes_the_verified_archive"],
        [_BK + "test_offsite_fetch_validation.py::test_fetch_never_replaces_an_existing_local_file",
         _BK + "test_offsite_fetch.py::test_fetch_refuses_a_wrong_expected_digest_and_leaves_no_file"]),
    ("command", "import_backup_archive"): _cmd(
        [_BK + "test_import_preflight_commands.py::test_successful_preflight_has_no_deployment_side_effects"],
        [_BK + "test_import_preflight_commands.py::test_preflight_and_import_commands_share_the_same_refusal"]),
    ("command", "preflight_backup_import"): _cmd(
        [_BK + "test_import_preflight_commands.py::test_successful_preflight_has_no_deployment_side_effects"],
        [_BK + "test_import_preflight_commands.py::test_expected_digest_is_optional_but_still_computed"]),
    ("command", "recover_managed_capture"): _cmd(
        [_CMD + "test_recover_managed_capture_is_managed_only_and_superadmin_only"],
        [_CMD + "test_recover_managed_capture_is_managed_only_and_superadmin_only"],
        roles=[_CMD + "test_recover_managed_capture_is_managed_only_and_superadmin_only"],
        na={"tenancy": HOST_CMD["tenancy"]}),
    ("command", "recover_superadmin"): _cmd(
        [_BK + "test_recover_superadmin_command.py::test_establishes_the_durable_recovery_principal_under_quarantine"],
        [_BK + "test_recover_superadmin_command.py::test_refuses_outside_quarantine_and_leaves_the_password_untouched",
         _BK + "test_recover_superadmin_command.py::test_explicit_password_recovers_a_disabled_admin_without_acknowledging_quarantine"],
        roles=[_BK + "test_recover_superadmin_command.py::test_refuses_a_non_superadmin"], na={"tenancy": HOST_CMD["tenancy"]}),

    # ---------------------------------------------------------- data_export
    ("data-export-download-url", "POST"): E(
        "ExportJob",
        states=_all("ExportJob", "tests/data_export/test_api.py::test_download_token_is_job_bound_expires_and_is_single_use",
                    "tests/data_export/test_subject_lifecycle_edges_cx6.py::test_non_available_job_cannot_issue_a_signed_download",
                    _ADM + "test_an_export_download_url_is_issued_only_for_an_available_unexpired_job"),
        roles=["tests/data_export/test_api.py::test_staff_endpoints_require_manage_makerspace_in_the_target_tenant"],
        tenancy=SPACE_TENANCY),
    ("data-export-list-create", "POST"): E(
        "generic",
        states={"live": ["tests/data_export/test_api.py::test_export_lifecycle_audits_counts_never_rows_or_download_token"],
                "closed_or_archived": ["tests/data_export/test_api.py::test_create_checks_quota_inside_the_job_transaction",
                                       "tests/data_export/test_creator_quotas_cx7.py::test_export_creator_max_then_exact_refusal_preserves_job_and_enqueues_once"]},
        roles=["tests/data_export/test_api.py::test_staff_endpoints_require_manage_makerspace_in_the_target_tenant"],
        tenancy=SPACE_TENANCY),
    ("member-subject-export-download", "POST"): E(
        "ExportJob",
        states=_all("ExportJob", "tests/data_export/test_subject_access.py::test_export_request_queue_poll_download_and_audits",
                    "tests/data_export/test_subject_access.py::test_expired_job_cannot_get_signed_download",
                    "tests/data_export/test_subject_lifecycle_edges_cx6.py::test_non_available_job_cannot_issue_a_signed_download"),
        roles=["tests/data_export/test_subject_access.py::test_other_member_other_tenant_and_staff_cannot_download_subject_job"],
        tenancy=["tests/data_export/test_subject_access.py::test_other_member_other_tenant_and_staff_cannot_download_subject_job",
                 _ROLES + "test_a_member_of_one_space_gets_the_unknown_answer_for_another_space"]),
    ("member-subject-export-list", "POST"): E(
        "generic",
        states={"live": ["tests/data_export/test_subject_access.py::test_export_request_queue_poll_download_and_audits"],
                "closed_or_archived": ["tests/data_export/test_subject_access.py::test_module_and_feature_off_return_400_and_create_nothing",
                                       "tests/data_export/test_subject_lifecycle_edges_cx6.py::test_missing_membership_refuses_creation_with_no_job_or_audit"]},
        roles=["tests/data_export/test_subject_access.py::test_throttle_survives_cache_reset_and_request_cannot_choose_subject"],
        tenancy=[_ROLES + "test_a_member_of_one_space_gets_the_unknown_answer_for_another_space"]),

    # ----------------------------------------------------------- encryption
    ("admin-platform-space-archive-key", "POST"): E(
        "generic",
        states={"live": [_KEYS + "test_an_archive_key_job_is_refused_for_an_archive_that_is_not_this_spaces_stale_one"],
                "closed_or_archived": [_KEYS + "test_an_archive_key_job_is_refused_for_an_archive_that_is_not_this_spaces_stale_one"]},
        roles=PLAT, tenancy=[_KEYS + "test_an_archive_key_job_is_refused_for_an_archive_that_is_not_this_spaces_stale_one"]),
    ("admin-platform-space-key-rotate", "POST"): E(
        "generic",
        states={"live": [_KEYS + "test_a_rotation_starts_once_is_refused_while_running_and_allowed_again_after_it_finishes",
                         "tests/encryption/test_key_rotation.py::test_rotation_switches_writes_reencrypts_rows_and_retires_the_old_version"],
                "closed_or_archived": [_KEYS + "test_a_rotation_without_encryption_is_refused_and_starts_nothing",
                                       "tests/encryption/test_key_rotation.py::test_one_running_job_per_space_and_chunks_are_idempotent"]},
        roles=PLAT, tenancy=[_KEYS + "test_an_unknown_space_is_a_404_and_a_stale_login_is_refused"]),
    ("makerspaces_makerspace_keys", "*"): E(
        "generic",
        states={"live": ["tests/encryption/test_key_rotation.py::test_control_keys_page_rotates_after_reauthentication"],
                "closed_or_archived": [_CTL + "test_a_non_superuser_never_reaches_a_platform_control_page_and_a_post_changes_nothing"]},
        roles=GATE, tenancy=SPACE_TENANCY),
    ("command", "backfill_scoped_pii"): _cmd(
        ["tests/encryption/test_backfill.py::test_backfill_encrypts_only_registered_fields"],
        ["tests/encryption/test_rollout.py::test_backfill_uses_bounded_pk_batches_and_resume_checkpoint",
         "tests/encryption/test_backfill.py::test_dry_run_is_key_free_and_mutation_requires_the_flag"]),
    ("command", "bind_pii_search_key"): _cmd(
        ["tests/encryption/test_reindex.py::test_bind_creates_generation_and_audits"],
        ["tests/encryption/test_reindex.py::test_bind_requires_active_superuser"],
        roles=["tests/encryption/test_reindex.py::test_bind_requires_active_superuser"], na={"tenancy": HOST_CMD["tenancy"]}),
    ("command", "close_pii_write_fence"): _cmd(
        ["tests/encryption/test_write_fence.py::test_close_and_open_commands_require_and_record_an_operation"],
        ["tests/encryption/test_write_fence.py::test_exclusive_close_waits_for_an_inflight_shared_writer"]),
    ("command", "decrypt_scoped_pii"): _cmd(
        ["tests/encryption/test_rollout.py::test_decrypt_rollback_is_fenced_authenticated_resumable_and_removes_indexes"],
        ["tests/encryption/test_rollout.py::test_rollback_rejects_an_overflow_without_touching_source_or_index"]),
    ("command", "open_pii_write_fence"): _cmd(
        ["tests/encryption/test_write_fence.py::test_close_and_open_commands_require_and_record_an_operation"],
        ["tests/encryption/test_write_fence.py::test_matching_operation_guc_permits_only_its_closed_fence"]),
    ("command", "redact_platform_email_logs"): _cmd(
        ["tests/encryption/test_rollout.py::test_closed_enable_transition_can_redact_platform_logs_before_encryption_is_enabled"],
        ["tests/encryption/test_rollout.py::test_flag_off_mutations_refuse_then_closed_enable_transition_redacts_platform_logs"]),
    ("command", "reindex_scoped_pii"): _cmd(
        ["tests/encryption/test_reindex.py::test_verify_only_passes_when_indexes_present"],
        ["tests/encryption/test_reindex.py::test_verify_only_flags_missing_index",
         "tests/encryption/test_rotation.py::test_search_rotation_fence_rejects_old_fingerprint_until_complete_generation_is_active"]),

    # ------------------------------------------------------ hosting_requests
    ("admin-makerspace-hosting-invitation-cancel", "POST"): E(
        "HostingRequest", states=_all("HostingRequest", _HRS + "test_an_invitation_is_cancelled_only_from_invited_or_pending_verification",
                                      _HR + "test_invitations_api.py::test_cancel_scope_and_state_rules"),
        roles=[_HR + "test_invitations_api.py::test_staff_without_manage_makerspace_is_refused"],
        tenancy=[_HR + "test_invitations_api.py::test_cancel_scope_and_state_rules", *SPACE_TENANCY]),
    ("admin-makerspace-hosting-invitations", "POST"): E(
        "generic",
        states={"live": [_HR + "test_invitations_api.py::test_space_manager_invites_with_own_organization_only"],
                "closed_or_archived": [_HR + "test_invitations_api.py::test_other_tenant_staff_and_archived_spaces_are_refused"]},
        roles=[_HR + "test_invitations_api.py::test_staff_without_manage_makerspace_is_refused"],
        tenancy=[_HR + "test_invitations_api.py::test_other_tenant_staff_and_archived_spaces_are_refused", *SPACE_TENANCY]),
    ("admin-organization-hosting-invitation-cancel", "POST"): E(
        "HostingRequest", states=_all("HostingRequest", _HRS + "test_an_organization_invitation_cancel_follows_the_same_table"),
        roles=[_HR + "test_invitations_api.py::test_organization_invite_needs_member_governance"],
        tenancy=[_HR + "test_invitations_api.py::test_tenant_origin_scopes_makerspace_routes_and_refuses_organization_routes"]),
    ("admin-organization-hosting-invitations", "POST"): E(
        "generic",
        states={"live": [_HR + "test_invitations_api.py::test_organization_invite_needs_member_governance"],
                "closed_or_archived": [_HR + "test_invitations_api.py::test_tenant_origin_scopes_makerspace_routes_and_refuses_organization_routes"]},
        roles=[_HR + "test_invitations_api.py::test_organization_invite_needs_member_governance"],
        tenancy=[_HR + "test_invitations_api.py::test_tenant_origin_scopes_makerspace_routes_and_refuses_organization_routes"]),
    ("hosting_requests_hostingrequest_create_makerspace", "*"): E(
        "HostingRequest",
        states={**_all("HostingRequest", _HR + "test_workflow.py::test_link_refuses_non_accepted_and_already_linked_rows",
                       _HR + "test_control_admin.py::test_create_makerspace_requires_recent_reauth_and_an_accepted_row"),
                "accepted": [_HR + "test_control_admin.py::test_round_trip_creates_with_own_organization_for_a_join_request_and_links_once",
                             _HR + "test_control_admin.py::test_create_makerspace_requires_recent_reauth_and_an_accepted_row"]},
        na=GLOBAL_SUPER, roles=[_HR + "test_control_admin.py::test_non_superuser_cannot_open_the_changelist", *GATE]),
    ("control-action", "hosting_requests.hostingrequest.accept_selected"): E(
        "HostingRequest",
        states=_all("HostingRequest", _HR + "test_workflow.py::test_accept_from_any_other_state_is_a_409",
                    _HR + "test_workflow.py::test_accept_and_reject_each_write_exactly_one_literal_audit_row",
                    _HR + "test_control_admin.py::test_accept_and_reject_route_through_the_workflow"),
        na=GLOBAL_SUPER, roles=[_HR + "test_workflow.py::test_decisions_need_a_superadmin", _HR + "test_control_admin.py::test_non_superuser_cannot_open_the_changelist"]),
    ("control-action", "hosting_requests.hostingrequest.approve_and_create_selected"): E(
        "HostingRequest", states=_all("HostingRequest", _HRS + "test_approve_and_create_runs_only_from_submitted_or_accepted"),
        na=GLOBAL_SUPER, roles=[_HR + "test_workflow.py::test_decisions_need_a_superadmin", _HR + "test_control_admin.py::test_non_superuser_cannot_open_the_changelist"]),
    ("control-action", "hosting_requests.hostingrequest.reject_selected"): E(
        "HostingRequest", states=_all("HostingRequest", _HRS + "test_rejecting_is_allowed_from_submitted_accepted_and_changes_requested_only",
                                      _HR + "test_workflow.py::test_reject_from_a_disallowed_state_is_a_409"),
        na=GLOBAL_SUPER, roles=[_HR + "test_workflow.py::test_decisions_need_a_superadmin", _HR + "test_control_admin.py::test_non_superuser_cannot_open_the_changelist"]),
    ("control-action", "hosting_requests.hostingrequest.request_changes_selected"): E(
        "HostingRequest", states=_all("HostingRequest", _HRS + "test_request_changes_moves_only_a_submitted_request"),
        na=GLOBAL_SUPER, roles=[_HR + "test_workflow.py::test_decisions_need_a_superadmin", _HR + "test_control_admin.py::test_non_superuser_cannot_open_the_changelist"]),
    ("public-hosting-invitation-resolve", "POST"): E(
        "generic",
        states={"live": [_HR + "test_invitations_api.py::test_expired_invitation_is_404_and_resubmit_rotates_the_access_token"],
                "closed_or_archived": [_HRS + "test_an_expired_invitation_answers_like_an_unknown_one"]},
        na=PUBLIC),
    ("public-hosting-invitation-submit", "POST"): E(
        "HostingRequest", states=_all("HostingRequest", _HRS + "test_an_invitation_answer_is_taken_only_while_the_invitation_is_open"),
        na=PUBLIC),
    ("public-hosting-request-open", "POST"): E(
        "HostingRequest", states=_all("HostingRequest", _HRS + "test_opening_a_link_verifies_only_a_pending_request_and_is_a_read_otherwise"),
        na=PUBLIC),
    ("public-hosting-request-resubmit", "POST"): E(
        "HostingRequest", states=_all("HostingRequest", _HRS + "test_a_resubmission_is_taken_only_from_changes_requested"),
        na=PUBLIC),
    ("public-hosting-request-submit", "POST"): E(
        "generic",
        states={"live": [_HR + "test_public_api.py::test_submit_answers_202_and_mails_a_generic_fragment_link"],
                "closed_or_archived": [_HR + "test_open_cap_975.py::test_closing_applications_stops_new_requests_but_not_the_existing_ones",
                                       _HR + "test_self_host_inert.py::test_every_route_404s_and_config_has_no_flag_on_self_host"]},
        na=PUBLIC),

    # ------------------------------------------------------- tenant_migration
    ("admin-makerspace-selfhost-move-request", "POST"): E(
        "SelfHostMove", states=_all("SelfHostMove", _MOVE + "test_a_space_manager_requests_once_and_may_ask_again_after_a_terminal_answer"),
        roles=[_MOVE + "test_a_member_and_a_foreign_manager_cannot_request_a_move", _TM + "test_selfhost_move_roundtrip.py::test_only_the_superadmin_runs_a_move"],
        tenancy=[_MOVE + "test_a_member_and_a_foreign_manager_cannot_request_a_move", *SPACE_TENANCY]),
    ("admin-platform-selfhost-move-approve", "POST"): E(
        "SelfHostMove", states=_all("SelfHostMove", _MOVE + "test_a_decision_is_taken_once_and_only_from_requested"),
        na=NO_TENANT, roles=[_MOVE + "test_an_unknown_move_is_a_404_on_every_platform_move_route", *PLAT]),
    ("admin-platform-selfhost-move-reject", "POST"): E(
        "SelfHostMove", states=_all("SelfHostMove", _MOVE + "test_a_decision_is_taken_once_and_only_from_requested"),
        na=NO_TENANT, roles=PLAT),
    ("admin-platform-selfhost-move-export", "POST"): E(
        "SelfHostMove", states=_all("SelfHostMove", _MOVE + "test_the_export_claim_runs_only_from_approved_or_failed"),
        na=NO_TENANT, roles=PLAT),
    ("admin-platform-selfhost-move-discard", "POST"): E(
        "SelfHostMove", states=_all("SelfHostMove", _MOVE + "test_discarding_deletes_a_file_once_and_is_silent_when_there_is_none"),
        na=NO_TENANT, roles=PLAT),
    ("admin-platform-selfhost-move-download-url", "POST"): E(
        "SelfHostMove", states=_all("SelfHostMove", _MOVE + "test_the_download_link_exists_only_for_an_exported_file"),
        na=NO_TENANT, roles=PLAT),
    ("tenant_migration_selfhostmoverequest_run", "*"): E(
        "SelfHostMove", states=_all("SelfHostMove", _MOVE + "test_the_export_claim_runs_only_from_approved_or_failed"),
        na=GLOBAL_SUPER, roles=GATE),
    ("control-action", "tenant_migration.selfhostmoverequest.approve_moves"): E(
        "SelfHostMove", states=_all("SelfHostMove", _MOVE + "test_a_decision_is_taken_once_and_only_from_requested"),
        na=GLOBAL_SUPER, roles=GATE),
    ("control-action", "tenant_migration.selfhostmoverequest.reject_moves"): E(
        "SelfHostMove", states=_all("SelfHostMove", _MOVE + "test_a_decision_is_taken_once_and_only_from_requested"),
        na=GLOBAL_SUPER, roles=GATE),
    ("command", "export_portable_tenant_dump"): _cmd(
        [_CMD + "test_the_portable_export_refuses_before_writing_anything"],
        [_CMD + "test_the_portable_export_refuses_before_writing_anything"],
        roles=[_CMD + "test_the_portable_export_refuses_before_writing_anything"], na={"tenancy": HOST_CMD["tenancy"]}),
    ("command", "export_tenant_migration_archive"): _cmd(
        [_TM + "test_cli_export_sovereignty_bk66.py::test_target_keyed_export_is_not_subject_to_the_platform_gate"],
        [_TM + "test_cli_export_sovereignty_bk66.py::test_command_refuses_with_a_clear_error"],
        roles=[_TM + "test_cli_export_sovereignty_bk66.py::test_builder_refuses_platform_key_when_superadmin_access_is_off"], na={"tenancy": HOST_CMD["tenancy"]}),
    ("command", "import_portable_tenant_dump"): _cmd(
        [_TM + "test_selfhost_move_roundtrip.py::test_a_space_moves_to_a_fresh_server_and_its_staff_sign_in_there"],
        [_CMD + "test_the_portable_import_refuses_a_missing_archive_bad_decisions_and_an_unknown_actor"],
        roles=[_CMD + "test_the_portable_import_refuses_a_missing_archive_bad_decisions_and_an_unknown_actor"], na={"tenancy": HOST_CMD["tenancy"]}),
    ("command", "stop_portable_import"): _cmd(
        [_TM + "test_offline_stop.py::test_an_import_that_cannot_be_finished_is_stopped_and_imported_again"],
        [_TM + "test_offline_stop_local.py::test_a_deletion_that_was_interrupted_goes_on"],
        na={"tenancy": HOST_CMD["tenancy"], "roles": HOST_CMD["roles"]}),
    ("command", "recover_source_migration_gate"): _cmd(
        [_TM + "test_source_gate_recovery.py::test_recovery_command_requires_pre_cutover_state_and_audits_platform_scope"],
        [_TM + "test_source_gate_recovery.py::test_recovery_requires_expiry_no_lock_and_pre_cutover"]),
    ("tenant-migration-disclosure-approvals", "POST"): E(
        "generic",
        states={"live": [_ADM + "test_an_approval_needs_the_current_closure_digest_and_a_decision_for_everyone"],
                "closed_or_archived": [_ADM + "test_an_approval_needs_the_current_closure_digest_and_a_decision_for_everyone",
                                       _TM + "test_closure_admission_part12a.py::test_closure_change_after_approval_voids_export"]},
        roles=[*TM_ROLES, _TM + "test_api_part12a.py::test_manage_makerspace_cannot_request_portable_or_issue_its_download_token"], tenancy=SPACE_TENANCY),
    ("tenant-migration-disclosure-revoke", "POST"): E(
        "generic",
        states={"live": [_ADM + "test_revoking_is_scoped_to_the_space_and_audited_once"],
                "closed_or_archived": [_ADM + "test_revoking_is_scoped_to_the_space_and_audited_once"]},
        roles=TM_ROLES, tenancy=[_ADM + "test_revoking_is_scoped_to_the_space_and_audited_once", *SPACE_TENANCY]),
    ("tenant-migration-export-download-url", "POST"): E(
        "ExportJob", states=_all("ExportJob", _ADM + "test_an_export_download_url_is_issued_only_for_an_available_unexpired_job",
                                 _ADM + "test_an_expired_available_export_gets_no_download_url"),
        roles=[*TM_ROLES, _TM + "test_api_part12a.py::test_manage_makerspace_cannot_request_portable_or_issue_its_download_token"],
        tenancy=SPACE_TENANCY),
    ("tenant-migration-exports", "POST"): E(
        "generic",
        states={"live": [_TM + "test_closure_admission_part12a.py::test_planted_active_member_cannot_disclose_under_blanket_migration_approval"],
                "closed_or_archived": [_ADM + "test_an_export_is_refused_for_a_foreign_a_revoked_or_an_unknown_approval",
                                       _TM + "test_closure_admission_part12a.py::test_closure_change_after_approval_voids_export"]},
        roles=[*TM_ROLES, _TM + "test_api_part12a.py::test_manage_makerspace_cannot_request_portable_or_issue_its_download_token"],
        tenancy=[_ADM + "test_an_export_is_refused_for_a_foreign_a_revoked_or_an_unknown_approval", *SPACE_TENANCY]),
    ("tenant-migration-import-archive-chunk", "PATCH"): E(
        "generic",
        states={"live": [_TM + "test_import_chunked_upload.py::test_ordered_chunks_preserve_bytes_refresh_expiry_and_audit"],
                "closed_or_archived": [_TM + "test_import_chunked_upload.py::test_expired_session_refuses_further_writes",
                                       _TM + "test_import_chunked_upload.py::test_retry_or_wrong_offset_returns_authoritative_offset_without_writing",
                                       _TM + "test_import_chunked_upload.py::test_chunk_cannot_overflow_declared_total"]},
        na=NO_TENANT, roles=[_TM + "test_import_upload_contracts.py::test_non_superadmin_is_forbidden_on_every_upload_route", *TM_ROLES]),
    ("tenant-migration-import-archive-complete", "POST"): E(
        "generic",
        states={"live": [_TM + "test_import_chunked_upload.py::test_complete_is_idempotent_and_dispatches_only_after_commit"],
                "closed_or_archived": [_TM + "test_import_chunked_upload.py::test_complete_incomplete_upload_is_conflict",
                                       _TM + "test_import_chunked_upload.py::test_expired_session_refuses_further_writes"]},
        na=NO_TENANT, roles=[_TM + "test_import_upload_contracts.py::test_non_superadmin_is_forbidden_on_every_upload_route", *TM_ROLES]),
    ("tenant-migration-import-upload-start", "POST"): E(
        "generic",
        states={"live": [_TM + "test_import_chunked_upload.py::test_start_creates_empty_private_file_and_audit"],
                "closed_or_archived": [_TM + "test_import_upload_contracts.py::test_parser_itself_rejects_missing_invalid_oversized_or_short_length"]},
        na=NO_TENANT,
        roles=[_TM + "test_import_upload_contracts.py::test_non_superadmin_is_forbidden_on_every_upload_route", *TM_ROLES]),
    ("tenant-migration-import-decisions", "POST"): E(
        "generic",
        states={"live": [_TM + "test_stage4_review_fixes.py::test_import_detail_serializes_persisted_target_lifecycle",
                         _TM + "test_import_async_staging.py::test_staging_seals_rows_and_identity_endpoints_survive_full_archive_deletion"],
                "closed_or_archived": [_TM + "test_import_async_staging_races.py::test_pending_identity_post_refuses_before_decryption",
                                       _TM + "test_stage4_review_fixes.py::test_no_membership_decision_rejects_archived_required_dependents_at_boundary"]},
        na=NO_TENANT, roles=TM_ROLES),
    ("tenant-migration-import-run", "POST"): E(
        "generic",
        states={"live": [_TM + "test_import_brokerless_run.py::test_broker_view_dispatches_requester_and_identity",
                         _TM + "test_api_part12a.py::test_import_run_endpoint_claims_the_job_only_once"],
                "closed_or_archived": [_TM + "test_import_run_fencing.py::test_held_lock_makes_second_run_return_without_status_or_object_changes",
                                       _TM + "test_import_brokerless_run.py::test_broker_enqueue_failure_retains_503_contract"]},
        na=NO_TENANT, roles=TM_ROLES),
    ("tenant-migration-imports", "POST"): E(
        "generic",
        states={"live": [_TM + "test_import_async_staging.py::test_post_accepts_pending_upload_and_dispatches_once"],
                "closed_or_archived": [_TM + "test_import_async_staging.py::test_enqueue_exception_keeps_pending_job_and_archive",
                                       _TM + "test_import_async_staging.py::test_over_limit_upload_is_field_error_and_leaves_no_file"]},
        na=NO_TENANT,
        roles=[_TM + "test_import_async_staging.py::test_non_superadmin_upload_is_forbidden_and_leaves_no_file", *TM_ROLES]),
    ("tenant-migration-pairings", "POST"): E(
        "generic",
        states={"live": [_TM + "test_receipt_protocol.py::test_deployment_public_identity_is_stable_and_never_exposes_private_material"],
                "closed_or_archived": [_TM + "test_receipt_protocol.py::test_receipt_supplied_public_key_cannot_replace_the_pinned_key"]},
        na=NO_TENANT, roles=TM_ROLES),
    ("tenant-migration-source-archive", "POST"): E(
        "generic",
        states={"live": [_TM + "test_cutover.py::test_unarchive_refuses_migrated_out_but_allows_ordinary_archive"],
                "closed_or_archived": [_TM + "test_cutover.py::test_source_cutover_requires_the_quiesced_gate",
                                       _TM + "test_cutover.py::test_source_cutover_rolls_back_archive_receipt_and_handoff"]},
        roles=TM_ROLES, tenancy=SPACE_TENANCY),
    ("tenant-migration-source-quiesce", "POST"): E(
        "generic",
        states={"live": [_TM + "test_api_part12a.py::test_quiesce_endpoint_reasserts_the_archive_gate_lease"],
                "closed_or_archived": [_TM + "test_stage4_review_fixes.py::test_frozen_source_migration_control_routes_reach_views_instead_of_423"]},
        roles=TM_ROLES, tenancy=SPACE_TENANCY),
    ("tenant-migration-source-recover", "POST"): E(
        "generic",
        states={"live": [_TM + "test_cutover.py::test_reopen_retry_consumes_one_abort_receipt"],
                "closed_or_archived": [_TM + "test_cutover.py::test_source_cutover_requires_the_quiesced_gate"]},
        roles=TM_ROLES, tenancy=SPACE_TENANCY),
    ("tenant-migration-source-force-reopen", "POST"): E(
        "generic",
        states={"live": [_TM + "test_move_undo.py::test_a_space_that_did_not_move_has_nothing_to_undo"],
                "closed_or_archived": [_TM + "test_move_undo.py::test_a_dead_target_is_undone_by_name_and_recent_sign_in"]},
        roles=TM_ROLES, tenancy=SPACE_TENANCY),
    ("tenant-migration-source-pause", "POST"): E(
        "generic",
        states={"live": [_TM + "test_source_pause.py::test_an_open_space_has_no_pause_to_end"],
                "closed_or_archived": [_TM + "test_source_pause.py::test_an_unused_pause_ends_on_request"]},
        roles=TM_ROLES, tenancy=SPACE_TENANCY),
    ("tenant-migration-target-abort", "POST"): E(
        "generic",
        states={"live": [_TM + "test_cutover.py::test_reopen_retry_consumes_one_abort_receipt"],
                "closed_or_archived": [_TM + "test_cutover.py::test_active_target_cannot_abort"]},
        na=NO_TENANT, roles=TM_ROLES),
    ("tenant-migration-target-activate", "POST"): E(
        "generic",
        states={"live": [_TM + "test_cutover.py::test_activation_retry_returns_same_persisted_receipt"],
                "closed_or_archived": [_TM + "test_cutover.py::test_aborted_target_cannot_activate"]},
        na=NO_TENANT, roles=TM_ROLES),

    # ------------------------------------------------------------- tenant_rls
    ("command", "rls_status"): _cmd(
        ["tests/tenant_rls/test_context_boundary.py::test_management_commands_run_open"],
        ["tests/tenant_rls/test_context_boundary.py::test_management_commands_run_open"]),
    ("command", "rls_sync"): _cmd(
        ["tests/tenant_rls/test_flow_audit_platform_rls_sync.py::test_rls_sync_is_idempotent_and_reports_no_failure_or_unresolvable_table"],
        ["tests/tenant_rls/test_flow_audit_platform_rls_sync.py::test_rls_sync_is_idempotent_and_reports_no_failure_or_unresolvable_table"]),
    ("control-rls", "*"): E(
        "generic",
        states={"live": ["tests/encryption/test_key_rotation.py::test_control_rls_page_shows_the_mode"],
                "closed_or_archived": [_CTL + "test_a_non_superuser_never_reaches_a_platform_control_page_and_a_post_changes_nothing"]},
        na=NO_TENANT, roles=GATE),

    # --------------------------------------------- earlier FLOW-PLATFORM entries
    ("admin-backup-destination", "PATCH"): E(
        "generic",
        states={"live": [_D + "test_location_edit_validated_before_the_first_journal_row_is_refused_on_save",
                         _D + "test_credentials_and_retention_stay_editable_after_a_journal_exists"],
                "closed_or_archived": [_D + "test_edit_validated_before_a_retire_cannot_revive_or_recredential_the_retired_destination"]},
        na=NO_TENANT, roles=[_BK + "test_offsite_reauth_220e.py::test_destructive_offsite_actions_need_a_recent_reauthentication", *PLAT]),
    ("admin-space-restore-confirm", "POST"): E(
        "generic",
        states={"live": [_R + "test_confirm_moves_the_stage_and_writes_one_audit_row",
                         _R + "test_a_lost_audit_row_rolls_the_confirmation_back"],
                "closed_or_archived": [_R + "test_confirm_only_from_preview_ready"]},
        roles=[_R + "test_a_space_manager_cannot_confirm_or_abort_a_restore", *PLAT], tenancy=SPACE_TENANCY),
    ("admin-space-restore-abort", "POST"): E(
        "generic",
        states={"live": [_R + "test_a_lost_audit_row_rolls_the_abort_back"],
                "closed_or_archived": [_R + "test_abort_is_refused_once_applying_or_finished"]},
        roles=[_R + "test_a_space_manager_cannot_confirm_or_abort_a_restore", *PLAT], tenancy=SPACE_TENANCY),
}
