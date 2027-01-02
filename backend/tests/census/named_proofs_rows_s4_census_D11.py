"""D11 proofs registered by S4: report exports, platform writes and space moves."""
_EXPORT = "tests/operations/test_report_export_writes_d11.py::"
_OK = (_EXPORT + "test_an_export_is_queued_ticketed_and_downloaded_once",)
_NO = (_EXPORT + "test_export_writes_are_refused_to_everyone_else",)
_PLAT = "tests/admin_api/test_platform_writes_d11.py::"
_MOVE_FOREIGN = "tests/r2_superadmin_local/test_flow_audit_platform_roles.py::" \
    "test_a_foreign_space_id_answers_exactly_like_an_unknown_one"
_BULK = "tests/operations/test_persona_fx_lending_labels.py::"
_B01 = "tests/flows/test_flow_b01r2_routes.py::"

PROOFS = {(name, "POST"): (_OK, _NO) for name in (
    "report-export-job", "report-export-job-download", "report-export-job-ticket",
    "platform-tenant-report-job", "platform-tenant-report-download", "platform-tenant-report-ticket",
    "report-export-job-aggregate", "report-export-job-download-aggregate", "report-export-job-ticket-aggregate",
)}
# A download is refused by its ticket first, so these post a really issued ticket after the right is gone.
_TICKET_ENDS = (
    "tests/fork_parity/test_lim_h2_report_exports.py::"
    "test_browser_attachment_ticket_is_one_use_and_follows_session_revocation",
    "tests/census/test_report_export_roles_census_D07.py::"
    "test_report_export_roles_recheck_the_live_action_and_own_the_job",
)
PROOFS.update({(name, "POST"): (_OK, _NO + _TICKET_ENDS) for name in (
    "report-export-job-download", "platform-tenant-report-download", "report-export-job-download-aggregate")})
PROOFS[("platform-tenant-report-download", "POST")] = (
    _OK, _NO + _TICKET_ENDS + (_EXPORT + "test_a_ticket_issued_before_the_right_ended_downloads_nothing",))
_MOVE_ROLES = "tests/tenant_migration/test_tenant_migration_role_conditions_246.py::" \
    "test_no_built_in_role_reaches_a_tenant_migration_route"
PROOFS.update({
    ("tenant-migration-source-force-reopen", "POST"): (
        ("tests/tenant_migration/test_move_undo.py::test_a_dead_target_is_undone_by_name_and_recent_sign_in",),
        (_MOVE_ROLES, _MOVE_FOREIGN)),
    ("tenant-migration-source-pause", "POST"): (
        ("tests/tenant_migration/test_source_pause.py::test_an_unused_pause_ends_on_request",), (_MOVE_ROLES, _MOVE_FOREIGN)),
    ("admin-platform-announcement-retry-email", "POST"): (
        ("tests/fork_parity/test_fx_x_ops.py::test_sf37_retry_sends_only_failed_announcement_recipients",),
        (_PLAT + "test_announcement_retry_is_refused_below_superadmin_and_for_a_missing_notice",)),
    ("admin-platform-email-test", "POST"): (
        (_PLAT + "test_the_platform_mail_test_reaches_only_the_callers_address_and_is_audited",),
        (_PLAT + "test_the_platform_mail_test_is_refused_below_superadmin",)),
    ("admin-platform-hosting-invoice-extra-refund", "POST"): (
        (_PLAT + "test_an_extra_hosting_payment_is_refunded_over_the_route",),
        (_PLAT + "test_the_extra_refund_route_is_refused_without_authority_or_payment",)),
    ("admin-platform-hosting-request-resend-link", "POST"): (
        ("tests/fork_parity/test_fx_u_people_workflows.py::test_hosting_links_can_be_reissued_after_mail_failure",),
        (_PLAT + "test_resend_link_is_refused_below_superadmin_and_for_a_missing_request",)),
    ("admin-module-purge", "POST"): (
        ("tests/fork_parity/test_lim_h3_modules.py::"
         "test_module_purge_counts_cascades_and_only_deletes_after_superadmin_confirmation",),
        (_B01 + "test_platform_writes_are_refused_below_superadmin",)),
    ("qr-print-batch-items-bulk", "POST"): (
        (_BULK + "test_thirty_selected_items_join_a_batch_in_one_call",),
        (_BULK + "test_bulk_refuses_an_item_from_another_space_without_partial_writes",
         _B01 + "test_bulk_batch_items_refuse_outsiders_and_an_archived_batch")),
    ("report-schedule-take-over", "POST"): (
        (_PLAT + "test_a_whole_space_manager_takes_over_a_schedule_over_the_route",),
        (_PLAT + "test_taking_over_a_schedule_is_refused_without_the_whole_space_right",)),
})
