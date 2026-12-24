"""apps/events writers that stay audit-only or internal (decision 626; the module rules M1-M6 are decision 620).

AUDIT_ONLY rows are (id, regex over ``path::qualname``, reason, module-rule id) like families_audit_only_census_D15;
INTERNAL rows are (id, regex, reason). Every row was read against the writer's source: none of them has a recipient other than
the actor that decision 605-623 requires a notice for. The four silent transitions that decision 628 made notify
(staff-grant revoke, certificate revoked by an attendance correction, prize fulfilled, feedback survey opened): those four
now notify and are classified in families_events_notify_census_D15.
"""
from tests.census.families_module_rules_census_D15 import M1, M2, M3, M4, M5, M6, rule

E = r"^apps/events/"

AUDIT_ONLY = (
    # reads and exports recorded for audit
    rule("ticket-type-change-preview", E + r"views_ticketing_claims\.py::TicketTypeChangeView\.preview$", M3),
    rule("events-read-exports", E + r"(views_integration\.py::IntegrationEventParticipantsView\.get|views_registration_calendar\.py::MemberEventRegistrationCalendarView\.get|views_staff_lists\.py::EventStaffListExport\.get|views_ticket\.py::MemberEventTicketPngView\.get|id_cards_views_settings\.py::EventCardExtrasView\.get|mentoring/import_export\.py)", M3),
    # own-record self-service: the member's own token, photo, vote, score, name or feedback
    rule("events-self-service", E + r"(calendar_feed_tokens\.py|services_calendar_feeds\.py|certificates/holder\.py::set_holder_name|profile_photos/|judging/peoples_choice_votes\.py::cast|judging/scoring_workflow\.py::(score|rank)|feedback_modes\.py::submit_member_feedback|services_feedback\.py::(_submit_identified_locked|submit_anonymous_feedback|_submit_anonymous_locked)|contributions/crew_workflow\.py::signup|speaker_identity\.py::claim_speaker|judging/prize_shares\.py::(respond|_replace)|judging/prize_claims\.py::(submit\.run|remove\.run|_share_for))", M2),
    # scan / evidence / retained-source records
    rule("events-scan-evidence", E + r"(checkin_lists\.py::(scan|undo)|answer_derivations/workflow\.py|judging/sponsor_consent_workflow\.py|judging/prize_claims\.py::reveal|judging/peoples_choice_ballots\.py|submissions/integrity\.py|submissions/retention\.py|judging/provider_runtime\.py::JudgingProviders\.publish_retention_locked|programme/providers\.py)", M4),
    # ledger / hours / stock / quota adjustments
    rule("events-ledger", E + r"(volunteer_hours_adapter\.py|contributions/grant_sources\.py|submissions/quota\.py|machine_use_costs\.py|machine_use_services\.py|judging/prize_outcomes\.py::resolve_recovery\.run|judging/payouts\.py::reverse_payout|judging/peoples_choice_results\.py|judging/pairwise_workflow\.py|judging/scoring_workflow\.py::withdraw_locked)", M6),
    # a withdrawn ticket offer: the invited person is told by the link itself (the claim page answers "cancelled")
    rule("ticket-offer-withdrawn", E + r"transfers\.py::cancel_transfer$", M5),
    # staged / private steps: the affected party is told by the publishing, deciding or opening command
    rule("events-private-steps", E + r"(hackathons/(admission_stage_assign|admission_stage_review|review_workflow)\.py|hackathons/team_moderation\.py::grant_exception_locked|judging/finalists\.py::apply|judging/round_workflow\.py::(_open|transition\.run)|submissions/(stage_shortlists|stage_service|stage_staff|stage_triage|admission_reopen)\.py|staged_forms/stage_workflow\.py|programme/broadcast_(draft|preview|schedule)\.py|services_broadcasts\.py|services_staff_grants\.py::(?!revoke_grant)|services_feedback\.py::close_survey|collaborator_services\.py|services_series_collaboration\.py|services_series_organizers\.py|series_invites\.py|speaker_identity\.py::(assign_speaker|invite_speaker|remove_speaker)|certificates/(issuance|signatory_commands|publication)\.py|machine_booking_links\.py|judging/prize_shares\.py::record_split\.run)", M5),
    # configuration, catalogue, templates, design and schedule edits by staff
    rule("events-config", E + r"(addons\.py|embed_policy\.py|equipment_window\.py|passes\.py|id_cards_roles\.py|id_cards_views_settings\.py::EventCardSettingsView\.put|short_links\.py|ticketing\.py|ticketing_edit\.py|views_ticketing\.py|views_ticketing_staff\.py|views_participation\.py|services_images\.py|services_series_images\.py|services_series_templates\.py|services_deletion\.py|services_badges\.py|services_feedback\.py::configure_survey|feedback_modes\.py::record_anonymous_change|checkin_lists\.py::(reorder|update)|contributions/crew_workflow\.py::(reorder|update)|mentoring/chat_alerts\.py::set_routes|hackathons/(admission_config|admission_stages)\.py|judging/options\.py::update\.run|judging/boundary\.py::audit|staged_forms/transactions\.py::Context\.audit|certificates/(badge_designs|library|clone_designs|batches)\.py|contributions/clone\.py|contracts/clone_registration\.py|judging/clone\.py|website_copy\.py|website_revision_projection\.py|submissions/stage_config\.py)", M1),
)

INTERNAL = (
    ("events-submission-assets", E + r"submissions/(api_assets|asset_jobs|asset_workflow|cleanup_schedule|retention_jobs|storage_reconcile|portability|errors|integrity_jobs)\.py",
     "submission file upload, malware-scan, promotion, quota-reconcile and retention-cleanup job bookkeeping: the uploader sees the result in the project and no catalogue event models it"),
    ("events-staged-form-uploads", E + r"staged_forms/(upload_commands\.py|upload_workflow\.py::(claim_validation_locked|deleted_locked|expire_locked|finish_validation_locked))",
     "stage-form upload validation, deletion and expiry job bookkeeping for retained answer files; the form owner sees the file state in the form"),
    ("events-certificate-render", E + r"(certificates/(print_|library_artwork|library_capture|seed_)|services_certificate_templates\.py|certificates/holder\.py::record_)",
     "certificate and badge artwork, print-job and render bookkeeping (claims, leases, cleanup, previews); the certificate_ready notice comes from issuance, not from these steps"),
    ("events-website-assets", E + r"website_asset_cleanup\.py",
     "public event-website asset garbage collection with no member-facing state"),
)
