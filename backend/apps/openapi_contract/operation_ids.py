"""Explicit operationIds for routes drf-spectacular would otherwise name
identically and disambiguate with suffixes based on path order.

Keys are (HTTP method, schema path) pairs. Update this table when renaming
a listed route. Update its expected path in tests/api_r2/test_operation_ids_sg2.py
too. That test fails if the rename leaves the explicit mapping stale.
"""

# Pin both routes in each known collision. The full path distinguishes mounts
# of the same view, including lookups that differ only by a parameter name.
OPERATION_IDS = {
    ("GET", "/api/v1/admin/card-designs/{id}/revisions"): "api_v1_admin_card_designs_revisions_list",
    ("GET", "/api/v1/admin/card-designs/{id}/revisions/{revision}"): "api_v1_admin_card_designs_revisions_retrieve",
    ("GET", "/api/v1/admin/events/{id}/broadcasts/"): "api_v1_admin_events_broadcasts_list",
    ("GET", "/api/v1/admin/events/{id}/broadcasts/{campaign_id}/"): "api_v1_admin_events_broadcasts_retrieve",
    ("GET", "/api/v1/admin/events/{id}/help/"): "api_v1_admin_events_help_list",
    ("GET", "/api/v1/admin/events/{id}/help/{help_id}/"): "api_v1_admin_events_help_retrieve",
    ("GET", "/api/v1/admin/events/{id}/help-types/"): "api_v1_admin_events_help_types_list",
    ("GET", "/api/v1/admin/events/{id}/help-types/{type_id}/"): "api_v1_admin_events_help_types_retrieve",
    ("GET", "/api/v1/admin/events/{id}/judging-rounds/"): "api_v1_admin_events_judging_rounds_list",
    ("GET", "/api/v1/admin/events/{id}/judging-rounds/{round_id}/"): "api_v1_admin_events_judging_rounds_retrieve",
    ("GET", "/api/v1/admin/events/{id}/mentor-rounds/"): "api_v1_admin_events_mentor_rounds_list",
    ("GET", "/api/v1/admin/events/{id}/mentor-rounds/{round_id}/"): "api_v1_admin_events_mentor_rounds_retrieve",
    ("GET", "/api/v1/admin/events/{id}/prizes/"): "api_v1_admin_events_prizes_list",
    ("GET", "/api/v1/admin/events/{id}/prizes/{prize_id}/"): "api_v1_admin_events_prizes_retrieve",
    ("GET", "/api/v1/admin/events/{id}/reimbursements/claims/"): "api_v1_admin_events_reimbursements_claims_list",
    ("GET", "/api/v1/admin/events/{id}/reimbursements/claims/{claim_id}/"):
        "api_v1_admin_events_reimbursements_claims_retrieve",
    ("GET", "/api/v1/admin/events/{id}/roles/"): "api_v1_admin_events_roles_list",
    ("GET", "/api/v1/admin/events/{id}/roles/{assignment_id}/"): "api_v1_admin_events_roles_retrieve",
    ("GET", "/api/v1/admin/events/{id}/shifts/"): "api_v1_admin_events_shifts_list",
    ("GET", "/api/v1/admin/events/{id}/shifts/{shift_id}/"): "api_v1_admin_events_shifts_retrieve",
    ("GET", "/api/v1/admin/events/{id}/stage-forms/"): "api_v1_admin_events_stage_forms_list",
    ("GET", "/api/v1/admin/events/{id}/stage-forms/{stage_form_id}/"): "api_v1_admin_events_stage_forms_retrieve",
    ("GET", "/api/v1/admin/events/{id}/submissions/"): "api_v1_admin_events_submissions_list",
    ("GET", "/api/v1/admin/events/{id}/submissions/{submission_id}/"): "api_v1_admin_events_submissions_retrieve",
    ("GET", "/api/v1/admin/events/{id}/submissions/{submission_id}/integrity/"):
        "api_v1_admin_events_submissions_integrity_retrieve",
    ("GET", "/api/v1/admin/events/{id}/submissions/integrity/"): "api_v1_admin_events_submissions_integrity_list",
    ("GET", "/api/v1/admin/events/{id}/teams/"): "api_v1_admin_events_teams_list",
    ("GET", "/api/v1/admin/events/{id}/teams/{team_id}/"): "api_v1_admin_events_teams_retrieve",
    ("GET", "/api/v1/admin/events/{id}/tracks/"): "api_v1_admin_events_tracks_list",
    ("GET", "/api/v1/admin/events/{id}/tracks/{track_id}/"): "api_v1_admin_events_tracks_retrieve",
    ("GET", "/api/v1/admin/events/{id}/volunteer-postings/"): "api_v1_admin_events_volunteer_postings_list",
    ("GET", "/api/v1/admin/events/{id}/volunteer-postings/{posting_id}/"):
        "api_v1_admin_events_volunteer_postings_retrieve",
    ("GET", "/api/v1/admin/makerspace/{makerspace_id}/audit-verifications"):
        "api_v1_admin_makerspace_audit_verifications_list",
    ("GET", "/api/v1/admin/makerspace/{makerspace_id}/audit-verifications/{run_id}"):
        "api_v1_admin_makerspace_audit_verifications_retrieve",
    ("GET", "/api/v1/admin/makerspace/{makerspace_id}/disputes"): "api_v1_admin_makerspace_disputes_list",
    ("GET", "/api/v1/admin/makerspace/{makerspace_id}/disputes/{dispute_id}"):
        "api_v1_admin_makerspace_disputes_retrieve",
    ("GET", "/api/v1/admin/makerspace/{makerspace_id}/finance/entries"): "api_v1_admin_makerspace_finance_entries_list",
    ("GET", "/api/v1/admin/makerspace/{makerspace_id}/finance/entries/{entry_id}"):
        "api_v1_admin_makerspace_finance_entries_retrieve",
    ("POST", "/api/v1/admin/makerspace/{makerspace_id}/presence-displays/{id}/link"):
        "api_v1_admin_makerspace_presence_displays_link_rotate_create",
    ("POST", "/api/v1/admin/makerspace/{makerspace_id}/presence-displays/link"):
        "api_v1_admin_makerspace_presence_displays_link_provision_create",
    ("GET", "/api/v1/admin/makerspaces/{makerspace_id}/event-certificate-library/"):
        "api_v1_admin_makerspaces_event_certificate_library_list",
    ("GET", "/api/v1/admin/makerspaces/{makerspace_id}/event-certificate-library/{template_id}/"):
        "api_v1_admin_makerspaces_event_certificate_library_retrieve",
    ("GET", "/api/v1/admin/makerspaces/{makerspace_id}/event-certificate-library/{template_id}/revisions/"):
        "api_v1_admin_makerspaces_event_certificate_library_revisions_list",
    ("GET", "/api/v1/admin/makerspaces/{makerspace_id}/event-certificate-library/{template_id}/revisions/{revision_id}/"):
        "api_v1_admin_makerspaces_event_certificate_library_revisions_retrieve",
    ("GET", "/api/v1/admin/makerspaces/{makerspace_id}/event-payouts/"): "api_v1_admin_makerspaces_event_payouts_list",
    ("GET", "/api/v1/admin/makerspaces/{makerspace_id}/event-payouts/{obligation_id}/"):
        "api_v1_admin_makerspaces_event_payouts_retrieve",
    ("GET", "/api/v1/admin/makerspaces/{makerspace_id}/machine-materials"):
        "api_v1_admin_makerspaces_machine_materials_list",
    ("GET", "/api/v1/admin/makerspaces/{makerspace_id}/machine-materials/{id}"):
        "api_v1_admin_makerspaces_machine_materials_retrieve",
    ("GET", "/api/v1/admin/makerspaces/{makerspace_id}/member-units"): "api_v1_admin_makerspaces_member_units_list",
    ("GET", "/api/v1/admin/makerspaces/{makerspace_id}/member-units/{id}"):
        "api_v1_admin_makerspaces_member_units_retrieve",
    ("GET", "/api/v1/admin/makerspaces/{makerspace_id}/quizzes"): "api_v1_admin_makerspaces_quizzes_list",
    ("GET", "/api/v1/admin/makerspaces/{makerspace_id}/quizzes/{id}"): "api_v1_admin_makerspaces_quizzes_retrieve",
    ("GET", "/api/v1/admin/makerspaces/{makerspace_id}/saved-report-views"):
        "api_v1_admin_makerspaces_saved_report_views_list",
    ("GET", "/api/v1/admin/makerspaces/{makerspace_id}/saved-report-views/{id}"):
        "api_v1_admin_makerspaces_saved_report_views_retrieve",
    ("GET", "/api/v1/admin/makerspaces/{makerspace_id}/saved-views"): "api_v1_admin_makerspaces_saved_views_list",
    ("GET", "/api/v1/admin/makerspaces/{makerspace_id}/saved-views/{id}"):
        "api_v1_admin_makerspaces_saved_views_retrieve",
    ("GET", "/api/v1/admin/platform/backup-destinations"): "api_v1_admin_platform_backup_destinations_list",
    ("GET", "/api/v1/admin/platform/backup-destinations/{destination_id}"):
        "api_v1_admin_platform_backup_destinations_retrieve",
    ("GET", "/api/v1/booking-integration/bookings/"): "api_v1_booking_integration_bookings_list",
    ("GET", "/api/v1/booking-integration/bookings/{id}/"): "api_v1_booking_integration_bookings_retrieve",
    ("GET", "/api/v1/booking-integration/resources/"): "api_v1_booking_integration_resources_list",
    ("GET", "/api/v1/booking-integration/resources/{id}/"): "api_v1_booking_integration_resources_retrieve",
    ("GET", "/api/v1/events/"): "api_v1_events_list",
    ("GET", "/api/v1/events/{id}/"): "api_v1_events_retrieve",
    ("GET", "/api/v1/events/orders/"): "api_v1_events_orders_list",
    ("GET", "/api/v1/events/orders/{id}/"): "api_v1_events_orders_retrieve",
    ("GET", "/api/v1/integrations/makerspace/{makerspace_id}/channels"): "api_v1_integrations_makerspace_channels_list",
    ("GET", "/api/v1/integrations/makerspace/{makerspace_id}/channels/{channel}"):
        "api_v1_integrations_makerspace_channels_retrieve",
    ("GET", "/api/v1/member/event-payouts/"): "api_v1_member_event_payouts_list",
    ("GET", "/api/v1/member/event-payouts/{obligation_id}/"): "api_v1_member_event_payouts_retrieve",
    ("GET", "/api/v1/member/makerspaces/{makerspace_id}/account/exports"):
        "api_v1_member_makerspaces_account_exports_list",
    ("GET", "/api/v1/member/makerspaces/{makerspace_id}/account/exports/{job_id}"):
        "api_v1_member_makerspaces_account_exports_retrieve",
    ("GET", "/api/v1/member/makerspaces/{makerspace_id}/directory"): "api_v1_member_makerspaces_directory_list",
    ("GET", "/api/v1/member/makerspaces/{makerspace_id}/directory/{membership_id}"):
        "api_v1_member_makerspaces_directory_retrieve",
    ("GET", "/api/v1/member/makerspaces/{makerspace_id}/event-registrations/{id}/calendar.ics"):
        "api_v1_member_makerspaces_event_registrations_calendar_by_registration_retrieve",
    ("GET", "/api/v1/member/makerspaces/{makerspace_id}/event-registrations/calendar.ics"):
        "api_v1_member_makerspaces_event_registrations_calendar_feed_retrieve",
    ("GET", "/api/v1/member/makerspaces/{makerspace_id}/events/{id}/help/"):
        "api_v1_member_makerspaces_events_help_list",
    ("GET", "/api/v1/member/makerspaces/{makerspace_id}/events/{id}/help/{help_id}/"):
        "api_v1_member_makerspaces_events_help_retrieve",
    ("GET", "/api/v1/member/makerspaces/{makerspace_id}/events/{id}/participant-resumes/"):
        "api_v1_member_makerspaces_events_participant_resumes_list",
    ("GET", "/api/v1/member/makerspaces/{makerspace_id}/events/{id}/participant-resumes/{asset_id}/"):
        "api_v1_member_makerspaces_events_participant_resumes_retrieve",
    ("GET", "/api/v1/member/makerspaces/{makerspace_id}/events/{id}/role-applications/"):
        "api_v1_member_makerspaces_events_role_applications_list",
    ("GET", "/api/v1/member/makerspaces/{makerspace_id}/events/{id}/role-applications/{assignment_id}/"):
        "api_v1_member_makerspaces_events_role_applications_retrieve",
    ("GET", "/api/v1/member/makerspaces/{makerspace_id}/events/{id}/role-postings/"):
        "api_v1_member_makerspaces_events_role_postings_list",
    ("GET", "/api/v1/member/makerspaces/{makerspace_id}/events/{id}/role-postings/{posting_id}/"):
        "api_v1_member_makerspaces_events_role_postings_retrieve",
    ("GET", "/api/v1/member/makerspaces/{makerspace_id}/events/{id}/shift-signups/"):
        "api_v1_member_makerspaces_events_shift_signups_list",
    ("GET", "/api/v1/member/makerspaces/{makerspace_id}/events/{id}/shift-signups/{signup_id}/"):
        "api_v1_member_makerspaces_events_shift_signups_retrieve",
    ("GET", "/api/v1/member/makerspaces/{makerspace_id}/events/{id}/teams/"):
        "api_v1_member_makerspaces_events_teams_list",
    ("GET", "/api/v1/member/makerspaces/{makerspace_id}/events/{id}/teams/{team_id}/"):
        "api_v1_member_makerspaces_events_teams_retrieve",
    ("GET", "/api/v1/member/makerspaces/{makerspace_id}/orders/"): "api_v1_member_makerspaces_orders_list",
    ("GET", "/api/v1/member/makerspaces/{makerspace_id}/orders/{order_id}/"):
        "api_v1_member_makerspaces_orders_retrieve",
    ("GET", "/api/v1/member/makerspaces/{makerspace_id}/profile/timeline"):
        "api_v1_member_makerspaces_profile_timeline_list",
    ("GET", "/api/v1/member/makerspaces/{makerspace_id}/profile/timeline/{id}"):
        "api_v1_member_makerspaces_profile_timeline_retrieve",
    ("GET", "/api/v1/member/makerspaces/{makerspace_id}/quizzes"): "api_v1_member_makerspaces_quizzes_list",
    ("GET", "/api/v1/member/makerspaces/{makerspace_id}/quizzes/{id}"): "api_v1_member_makerspaces_quizzes_retrieve",
    ("GET", "/api/v1/member/profile/timeline"): "api_v1_member_profile_timeline_list",
    ("GET", "/api/v1/member/profile/timeline/{id}"): "api_v1_member_profile_timeline_retrieve",
    ("GET", "/api/v1/member/projects"): "api_v1_member_projects_list",
    ("GET", "/api/v1/member/projects/{id}"): "api_v1_member_projects_retrieve",
    ("GET", "/api/v1/member/shop/orders/"): "api_v1_member_shop_orders_list",
    ("GET", "/api/v1/member/shop/orders/{id}/"): "api_v1_member_shop_orders_retrieve",
    ("GET", "/api/v1/public/{makerspace_slug}/events-calendar.ics"):
        "api_v1_public_events_calendar_by_makerspace_retrieve",
    ("GET", "/api/v1/public/{makerspace_slug}/events/{public_token}/calendar.ics"):
        "api_v1_public_events_calendar_by_event_token_retrieve",
    ("GET", "/api/v1/public/event-codes/{code}/"): "api_v1_public_event_codes_by_code_retrieve",
    ("GET", "/api/v1/public/event-codes/{public_token}/"): "api_v1_public_event_codes_by_token_retrieve",
    ("GET", "/api/v1/public/event-programmes/{public_token}/gallery/"): "api_v1_public_event_programmes_gallery_list",
    ("GET", "/api/v1/public/event-programmes/{public_token}/gallery/{entry_public_id}/"):
        "api_v1_public_event_programmes_gallery_retrieve",
    ("GET", "/api/v1/public/organizations/"): "api_v1_public_organizations_list",
    ("GET", "/api/v1/public/organizations/{slug}/"): "api_v1_public_organizations_retrieve",
    ("GET", "/api/v1/space-displays/{token}/state/"): "api_v1_space_displays_state_by_path_token_retrieve",
    ("GET", "/api/v1/space-displays/state/"): "api_v1_space_displays_state_by_header_token_retrieve",
    ("GET", "/embed/{makerspace_slug}/{kind}/{public_token}/"): "embed_by_kind_and_token_retrieve",
    ("GET", "/embed/{makerspace_slug}/{public_token}/"): "embed_by_token_retrieve",
    ("GET", "/share/e/{code}/"): "share_e_by_code_retrieve",
    ("GET", "/share/e/{public_token}/"): "share_e_by_token_retrieve",
    ("GET", "/share/e/{code}/cover/"): "share_e_cover_by_code_retrieve",
    ("GET", "/share/e/{public_token}/cover/"): "share_e_cover_by_token_retrieve",
}
