"""AUDIT-ONLY module-rule families for the join/completeness lanes (INTEGRATE-2, decisions 970-984).

Each writer below changes state and is audited; nobody else is told by it (module rules M1-M6, decision 620). A rule is
(id, regex over ``path::qualname``, reason, module-rule id). They are consulted before the generic app rules.
"""
from tests.census.families_module_rules_census_D15 import M1, M2, M3, M5, M6, rule

RULES = (
    rule("join-account-photo", r"^apps/accounts/profile_photo_storage\.py::(finalize|_attach|remove)$", M2),
    rule("join-queue-reads", r"^apps/(event_reimbursements/queue_filters\.py::filtered|events/contributions/role_queue\.py::filtered"
         r"|events/hackathons/application_queue\.py::state_counts|operations/requests_hub/listing\.py::HubParams\.__init__)$", M3),
    rule("join-accounting-export-read", r"^apps/payments/views_accounting_export\.py::AccountingJournalExportView\.get$", M3),
    rule("join-quiz-config", r"^apps/forms_quiz/services_quiz\.py::(create_quiz|update_quiz|set_archived)$", M1),
    rule("join-quiz-attempts", r"^apps/forms_quiz/services_attempts\.py::(submit_attempt|grade_attempt)$"
         r"|^apps/forms_schema/quiz\.py::(grade|apply_manual_scores)$", M5),
    rule("join-groupings-config", r"^apps/groupings/(assign|services|smart_services|eligibility_services)\.py::", M1),
    rule("private-answer-reads", r"^apps/(bookings/views_booking_private_answers|events/views_registration_private_answers)\.py::", M3),
    rule("export-reads", r"^apps/(events/certificates/(holder\.py::_record_download|item_failures\.py::describe)|forms_quiz/views_results\.py::QuizAttemptExportView\.get"
         r"|hardware_requests/admin_request_review\.py::RequestReviewAdminMixin\.review_view|operations/ledger_audit\.py|operations/views_report_export_jobs\.py)", M3),
    rule("own-report-exports", r"^apps/(operations/report_export_jobs\.py::enqueue|payments/app_open\.py::record_app_open|accounts/walk_in_contact\.py::confirm)$", M2),
    rule("control-panel-edits", r"^apps/(inventory/(admin_assets|admin_forms)|machines/admin|procurement/admin)\.py::\w+\.save_model$", M1),
    rule("staff-switches", r"^apps/(machines/service_public_queue\.py::enable_public_queue|operations/report_schedule_holders\.py::take_over"
         r"|operations/report_delivery_retention\.py::delete_schedule|payments/currency_change\.py::confirm_currency_change"
         r"|space_controls/(services_access\.py::_move_shared_design|views_lifecycle\.py::(UnarchiveView\.run|_record_unarchive_cancel))"
         r"|events/(contributions/sponsor_workflow\.py::save_sponsor\.mutate|website_revisions\.py::prune_history_locked))$", M1),
    rule("stock-count-steps", r"^apps/(operations/(services_stocktake_cancel|views_qr_batch_bulk)\.py::|machines/consumable_usage\.py::record_claims$)", M6),
    rule("money-record-steps", r"^apps/(payments/price_drop/open_items\.py::settle|event_reimbursements/programme_workflow\.py::module_clock_changed)$", M6),
    rule("replaced-prize-shares", r"^apps/events/judging/prize_shares\.py::_keep_paid_claims$", M5),
)
