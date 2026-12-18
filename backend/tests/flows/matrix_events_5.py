"""Edit-flow registry for the `events` module (part 5/6) (decision 1123). GENERATED-SEED: promote `seen` evidence
into `states`/`roles`/`tenancy` as the FLOW lane reviews it; missing states count as uncovered."""
from tests.flows.matrix_kit import E

_SR = "tests/flows/test_sweep_events.py::test_roles_sweep_%s[%s]"  # EVT-GAP-A sweep (decisions 1094, 1150)
_ST = "tests/flows/test_sweep_events.py::test_tenancy_sweep_foreign_id_equals_missing_id[%s]"

EDIT_FLOW_MATRIX = {
    ("events-programme-admin-teams-import-commit", "POST"): E(
        "generic", roles=[_SR % ("staff_route", "events-programme-admin-teams-import-commit-POST")], tenancy=[_ST % "events-programme-admin-teams-import-commit-POST"],
    ),
    ("events-programme-admin-teams-import-preview", "POST"): E(
        "generic", roles=[_SR % ("staff_route", "events-programme-admin-teams-import-preview-POST")], tenancy=[_ST % "events-programme-admin-teams-import-preview-POST"],
    ),
    ("events-programme-admin-tracks-detail", "PATCH"): E(
        "generic",
    ),
    ("events-programme-admin-tracks-list", "POST"): E(
        "generic",
        states={"live": ["tests/events/test_staff_grant_my_limit.py::test_tracks_endpoint_is_readable_by_a_limited_co_organizer_but_scoped_to_their_tracks"]},
    ),
    ("events-programme-admin-volunteer-postings-detail", "PATCH"): E(
        "generic", roles=[_SR % ("staff_route", "events-programme-admin-volunteer-postings-detail-PATCH")], tenancy=[_ST % "events-programme-admin-volunteer-postings-detail-PATCH"],
    ),
    ("events-programme-admin-volunteer-postings-list", "POST"): E(
        "generic", roles=[_SR % ("staff_route", "events-programme-admin-volunteer-postings-list-POST")], tenancy=[_ST % "events-programme-admin-volunteer-postings-list-POST"],
    ),
    ("events-programme-library-artwork-finalize", "POST"): E(
        "generic", roles=[_SR % ("staff_route", "events-programme-library-artwork-finalize-POST")],
    ),
    ("events-programme-library-artwork-reserve", "POST"): E(
        "generic", tenancy=[_ST % "events-programme-library-artwork-reserve-POST"],
    ),
    ("events-programme-member-application-date-review", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-application-date-review-POST")],
    ),
    ("events-programme-member-application-detail", "PATCH"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-application-detail-PATCH")],
    ),
    ("events-programme-member-application-rsvp", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-application-rsvp-POST")],
    ),
    ("events-programme-member-application-submit", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-application-submit-POST")],
    ),
    ("events-programme-member-application-withdraw", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-application-withdraw-POST")],
    ),
    ("events-programme-member-attendance", "POST"): E(
        "generic",
        states={"live": ["tests/l21a_local/test_attendance_and_reaccept.py::test_reply_page_is_the_members_own_and_capability_gated"]},
        roles=["tests/l21a_local/test_attendance_and_reaccept.py::test_reply_page_is_the_members_own_and_capability_gated"],
    ),
    ("events-programme-member-certificate-approve", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-certificate-approve-POST")],
        states={"live": ["tests/idcards_best/certs/test_c4_signatories.py::test_routes_for_staff_and_signatory"]},
    ),
    ("events-programme-member-certificate-holder-name", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-certificate-holder-name-POST")],
    ),
    ("events-programme-member-crew-signup", "POST"): E(
        "generic",
        states={"live": ["tests/accounts/test_password_login_surfaces_p3ii.py::test_stale_unverified_signup_releases_email_but_verified_account_is_untouched", "tests/accounts/test_password_login_surfaces_p3ii.py::test_unverified_signup_session_is_verification_only_then_becomes_member", "tests/l21a_local/test_crew_withdraw_route_mod2.py::test_withdraw_is_off_with_the_crew_capability_and_the_row_is_kept"], "closed_or_archived": ["tests/l21a_local/test_crew_and_lists.py::test_crew_signup_link_is_closed_by_default_and_the_capability_gates_it", "tests/l21a_local/test_crew_withdraw_route_mod2.py::test_withdraw_ends_the_crew_place_and_cancels_its_registration"]},
        roles=["tests/l21a_local/test_crew_and_lists.py::test_crew_signup_link_is_closed_by_default_and_the_capability_gates_it", "tests/l21a_local/test_crew_withdraw_route_mod2.py::test_withdraw_is_off_with_the_crew_capability_and_the_row_is_kept"],
        tenancy=["tests/l21a_local/test_crew_withdraw_route_mod2.py::test_withdraw_twice_is_a_404_and_does_not_add_audit_rows"],
    ),
    ("events-programme-member-crew-withdraw", "POST"): E(
        "generic",
        states={"live": ["tests/l21a_local/test_crew_withdraw_route_mod2.py::test_a_member_with_no_crew_row_and_signed_out_cannot_withdraw", "tests/l21a_local/test_crew_withdraw_route_mod2.py::test_withdraw_is_off_with_the_crew_capability_and_the_row_is_kept", "tests/l21a_local/test_crew_withdraw_route_mod2.py::test_withdraw_on_another_tenants_event_is_404"], "closed_or_archived": ["tests/l21a_local/test_crew_withdraw_route_mod2.py::test_withdraw_ends_the_crew_place_and_cancels_its_registration"]},
        roles=["tests/l21a_local/test_crew_withdraw_route_mod2.py::test_a_member_with_no_crew_row_and_signed_out_cannot_withdraw", "tests/l21a_local/test_crew_withdraw_route_mod2.py::test_withdraw_is_off_with_the_crew_capability_and_the_row_is_kept"],
        tenancy=["tests/l21a_local/test_crew_withdraw_route_mod2.py::test_withdraw_on_another_tenants_event_is_404", "tests/l21a_local/test_crew_withdraw_route_mod2.py::test_withdraw_twice_is_a_404_and_does_not_add_audit_rows"],
    ),
    ("events-programme-member-gallery-consent-grant", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-gallery-consent-grant-POST")],
    ),
    ("events-programme-member-gallery-consent-withdraw", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-gallery-consent-withdraw-POST")],
    ),
    ("events-programme-member-help-cancel", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-help-cancel-POST")],
    ),
    ("events-programme-member-help-collection", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-help-collection-POST")],
        states={"live": ["tests/gap_crew_local/test_mentor_drop_in.py::test_drop_in_routes_over_http"]},
    ),
    ("events-programme-member-help-comments", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-help-comments-POST")],
    ),
    ("events-programme-member-help-reopen", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-help-reopen-POST")],
    ),
    ("events-programme-member-office-hours-booking-cancel", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-office-hours-booking-cancel-POST")],
    ),
    ("events-programme-member-office-hours-booking-create", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-office-hours-booking-create-POST")],
    ),
    ("events-programme-member-participant-resume-abort", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-participant-resume-abort-POST")],
    ),
    ("events-programme-member-participant-resume-complete", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-participant-resume-complete-POST")],
    ),
    ("events-programme-member-participant-resume-detail", "DELETE"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-participant-resume-detail-DELETE")],
    ),
    ("events-programme-member-participant-resume-from-saved", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-participant-resume-from-saved-POST")],
    ),
    ("events-programme-member-participant-resumes", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-participant-resumes-POST")],
    ),
    ("events-programme-member-peoples-choice-vote", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-peoples-choice-vote-POST")],
    ),
    ("events-programme-member-presentation-detail", "PATCH"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-presentation-detail-PATCH")],
        states={"live": ["tests/events/test_photo_owner_admission_r30_cx11a.py::test_photo_selection_repeats_owner_standing_before_any_key_preparation_and_restores", "tests/events/test_photo_source_admission_r31_cx11a.py::test_ineligible_previous_source_can_be_cleared_or_replaced_with_both_tenant_fences"], "closed_or_archived": ["tests/events/test_photo_source_admission_r31_cx11a.py::test_requested_source_off_or_revoked_refuses_before_preparation_writes_and_receipt_replay"]},
        tenancy=["tests/events/test_photo_source_admission_r31_cx11a.py::test_ineligible_previous_source_can_be_cleared_or_replaced_with_both_tenant_fences"],
    ),
    ("events-programme-member-prize-claim", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-prize-claim-POST")],
    ),
    ("events-programme-member-prize-claim-remove", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-prize-claim-remove-POST")],
    ),
    ("events-programme-member-prize-share-confirm", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-prize-share-confirm-POST")],
    ),
    ("events-programme-member-prize-share-decline", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-prize-share-decline-POST")],
    ),
    ("events-programme-member-prize-split", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-prize-split-POST")],
    ),
    ("events-programme-member-resume-consent-revoke", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-resume-consent-revoke-POST")],
    ),
    ("events-programme-member-resume-consents", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-resume-consents-POST")],
    ),
    ("events-programme-member-role-application-create", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-role-application-create-POST")],
    ),
    ("events-programme-member-role-application-date-review", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-role-application-date-review-POST")],
    ),
    ("events-programme-member-role-application-decline", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-role-application-decline-POST")],
    ),
    ("events-programme-member-role-application-detail", "PATCH"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-role-application-detail-PATCH")],
    ),
    ("events-programme-member-role-application-submit", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-role-application-submit-POST")],
    ),
    ("events-programme-member-role-application-withdraw", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-role-application-withdraw-POST")],
    ),
    ("events-programme-member-shift-apply", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-shift-apply-POST")],
    ),
    ("events-programme-member-shift-signup-check-in", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-shift-signup-check-in-POST")],
    ),
    ("events-programme-member-shift-signup-check-out", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-shift-signup-check-out-POST")],
    ),
    ("events-programme-member-shift-signup-withdraw", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-shift-signup-withdraw-POST")],
    ),
    ("events-programme-member-team-cancel", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-team-cancel-POST")],
    ),
    ("events-programme-member-team-comments", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-team-comments-POST")],
    ),
    ("events-programme-member-team-decline-request", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-team-decline-request-POST")],
    ),
    ("events-programme-member-team-finder-me", "PATCH"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-team-finder-me-PATCH")],
    ),
    ("events-programme-member-team-handover", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-team-handover-POST")],
    ),
    ("events-programme-member-team-remove-member", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-team-remove-member-POST")],
    ),
    ("events-programme-member-teams-accept", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-teams-accept-POST")],
    ),
    ("events-programme-member-teams-assets-abort", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-teams-assets-abort-POST")],
    ),
    ("events-programme-member-teams-assets-complete", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-teams-assets-complete-POST")],
    ),
    ("events-programme-member-teams-assets-list", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-teams-assets-list-POST")],
    ),
    ("events-programme-member-teams-assets-parts", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-teams-assets-parts-POST")],
    ),
    ("events-programme-member-teams-assets-resume", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-teams-assets-resume-POST")],
    ),
    ("events-programme-member-teams-detail", "PATCH"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-teams-detail-PATCH")],
    ),
    ("events-programme-member-teams-entry-fee", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-teams-entry-fee-POST")],
    ),
    ("events-programme-member-teams-invite", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-teams-invite-POST")],
    ),
    ("events-programme-member-teams-join-request", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-teams-join-request-POST")],
    ),
    ("events-programme-member-teams-leave", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-teams-leave-POST")],
    ),
    ("events-programme-member-teams-list", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-teams-list-POST")],
    ),
    ("events-programme-member-teams-lock", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-teams-lock-POST")],
    ),
    ("events-programme-member-teams-submission", "PATCH"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-teams-submission-PATCH")],
    ),
    ("events-programme-member-teams-submission-submit", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-teams-submission-submit-POST")],
    ),
    ("events-programme-member-teams-submission-withdraw", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "events-programme-member-teams-submission-withdraw-POST")],
    ),
    ("events-programme-tenant-admin-copy-to-event", "POST"): E(
        "generic", tenancy=[_ST % "events-programme-tenant-admin-copy-to-event-POST"],
    ),
    ("events-programme-tenant-admin-detail", "PATCH"): E(
        "generic", roles=[_SR % ("staff_route", "events-programme-tenant-admin-detail-PATCH")],
    ),
    ("events-programme-tenant-admin-import-event", "POST"): E(
        "generic", tenancy=[_ST % "events-programme-tenant-admin-import-event-POST"],
    ),
    ("events-programme-tenant-admin-list", "POST"): E(
        "generic", roles=[_SR % ("staff_route", "events-programme-tenant-admin-list-POST")], tenancy=[_ST % "events-programme-tenant-admin-list-POST"],
    ),
    ("member-collaborative-event-register", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "member-collaborative-event-register-POST")],
        states={"live": ["tests/events/test_collaborative_payments_p14.py::test_a_host_raised_charge_is_visible_from_the_space_it_was_incurred_through", "tests/events/test_collaborative_payments_p14.py::test_a_waitlisted_registration_promoted_after_a_purge_is_still_payable", "tests/events/test_collaborative_payments_p14.py::test_history_endpoint_reaches_the_partner_hosted_charge"], "closed_or_archived": ["tests/events/test_partner_consent_repair.py::test_closed_private_partner_list_exposes_consent_then_repairs_without_readmission"]},
        tenancy=["tests/events/test_lane_g_review_regressions.py::test_native_partner_calendar_uses_participation_tenant_and_exact_owner"],
    ),
    ("member-event-calendar-feed", "DELETE"): E(
        "generic", roles=[_SR % ("member_or_public_route", "member-event-calendar-feed-DELETE")],
    ),
    ("member-event-calendar-feed", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "member-event-calendar-feed-POST")],
        states={"live": ["tests/l18_local/test_calendar_feeds.py::test_existing_feeds_answer_404_while_their_switch_is_off_and_keep_their_rows"]},
        tenancy=["tests/l18_local/test_calendar_feeds.py::test_existing_feeds_answer_404_while_their_switch_is_off_and_keep_their_rows"],
    ),
}


# EVT-GAP-D promotion of the states cells (decisions 1150, 1169, 1172).
from .evt_events_gap_d import apply as _apply_gap_d  # noqa: E402

_apply_gap_d(EDIT_FLOW_MATRIX)


# EVT-ROLES promotion of the roles and tenancy cells (decisions 733, 1150, 1168, 1169).
from .evtr_evidence import apply as _apply_evtr  # noqa: E402

_apply_evtr(EDIT_FLOW_MATRIX)

# EVT-FINISH promotion (decisions 1224, 1228).
from .evtfin_evidence import apply as _apply_evtfin  # noqa: E402

_apply_evtfin(EDIT_FLOW_MATRIX)
