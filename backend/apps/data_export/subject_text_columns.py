"""Free-text columns that a person's own export copies, each one looked at (decision 2256).

They are the person's own words, a code, a label, or an answer that a member screen already shows. A staff note or
text about somebody else is in ``subject_private_columns`` instead. A new free-text column on an exported row is in
neither place, so ``subject_left_out.problems()`` stops the build until somebody has decided.
"""

_READABLE = {
    "accounts.User": "display_name email first_name last_name phone preferred_locale username",
    "apiclients.ApiKeyRequest": "allowed_origins label reason resolution_note",
    "bookings.Booking": "custom_answers decision_reason email name note phone pricing_snapshot status_before_cancel",
    "bookings.BookingCheckInEvent": "source",
    "card_designs.CardPhotoEraserOptOut": "notice_version",
    "card_designs.StaffCard": "number_text revoked_reason roles",
    "devices.PrinterJob": "external_job_id failure_reason machine_name service_request_name telemetry_state",
    "event_reimbursements.ClaimAppeal": "statement",
    "event_reimbursements.ClaimAttendanceAttestation": "reason_code",
    "event_reimbursements.ClaimDecision": "currency reason_code",
    "event_reimbursements.ClaimLine": "category description original_currency route source_note traveller vendor",
    "event_reimbursements.ClaimLineDecision": "reason_code",
    "event_reimbursements.ClaimRevision": "currency",
    "event_reimbursements.GrantAward": "currency reason_code",
    "event_reimbursements.GrantRequest": (
        "category_estimates currency destination estimated_cost itinerary mode need_statement origin "
        "reason_code"),
    "event_reimbursements.ReimbursementClaim": "domain_closure_reason_code draft_payload",
    "events.ApplicationReviewConflict": "reason_code",
    "events.EventAttendanceCertificate": (
        "content_type event_timezone_name event_title issuer_name layout_snapshot recipient_name"),
    "events.EventAttendanceReply": "note",
    "events.EventBookingDecision": "billing_owner intent",
    "events.EventCertificateSignatory": "name title",
    "events.EventCrewMember": "answers crew_role dietary",
    "events.EventFeedbackResponse": "answers_snapshot",
    "events.EventHelpComment": "body",
    "events.EventHelpRequest": "structured_zone summary",
    "events.EventIdCard": "photo_consent_version photo_content_type printed_name",
    "events.EventMemberPresentation": "public_card_scopes source_revision",
    "events.EventOrder": "currency pricing_snapshot",
    "events.EventOrderLine": "label",
    "events.EventOrderSeat": "attendee_email seating_problem",
    "events.EventRegistration": (
        "custom_answers email host_waiver_version_accepted name phone quoted_currency status_before_cancel"),
    "events.EventRoleAnswerRevision": "answers",
    "events.EventRoleAssignment": (
        "answers availability delegated_permissions host_waiver_version_accepted skills track_ids"),
    "events.EventShiftAttendance": "source",
    "events.GalleryConsentRevision": "action scope selection",
    "events.HackathonApplication": "answers_snapshot optional_consents profile_snapshot",
    "events.HackathonApplicationAnswerRevision": "answers_snapshot profile_snapshot",
    "events.HackathonFinderProfile": "intro skills",
    "events.HackathonParticipantAsset": (
        "canonical_mime declared_mime extension failure_code kind media_metadata original_filename "
        "policy_name purpose scan_backend scan_status scan_version state subtype"),
    "events.HackathonPrizeClaim": "country method template_key",
    "events.HackathonPrizePayout": "currency method reference",
    "events.HackathonTeamException": "reason_code",
    "events.MentorConflict": "reason",
    "events.MentorProfile": "affiliation availability skills",
    "events.ParticipantSponsorResumeConsent": "purpose",
    "events.SponsorResumeConsentHistory": "reason_code state",
    "events.StageFormAsset": (
        "canonical_mime declared_mime error_code original_filename question_id scan_status scanner_version"),
    "events.StageFormAssignment": "cancellation_reason_code policy_snapshot reassignment_reason_code trigger_key",
    "events.StageFormResponse": "answers_snapshot",
    "events.StageFormResponseRevision": "answers_snapshot",
    "events.SubmissionAsset": (
        "canonical_mime declared_mime extension failure_code kind media_metadata original_filename "
        "policy_name purpose scan_backend scan_status scan_version state subtype"),
    "events.TeamComment": "encrypted_body",
    "evidence.EvidencePhoto": "content_type",
    "forms_quiz.QuizAttempt": "answers result",
    "hardware_requests.HardwareRequest": (
        "box_issue_checklist rejection_reason requested_for requester_contact_email requester_contact_phone "
        "requester_name requester_username"),
    "hardware_requests.HardwareRequestItem": "issue_checklist",
    "hardware_requests.PublicProblemReport": "note",
    "hardware_requests.PublicToolLoan": "asset_ids qr_ids target_label target_type",
    "hardware_requests.ReturnEvent": "kit_checklist",
    "id_programmes.IdProgrammeCard": "answers email id_number name photo_consent_version photo_content_type",
    "integrations.MessagingConsent": "phone_e164",
    "integrations.NotificationRecipient": "event",
    "inventory.EquipmentConsumablePlan": "lines",
    "inventory.EquipmentKitAllocation": "lines",
    "machines.MachineServiceRequest": (
        "capability_payload changes_code changes_message contact_email contact_phone description fail_code "
        "fail_fault failure_outcome material_note member_note payment_status pickup_code pickup_location "
        "quote_snapshot reason reject_code requester_name run_consumable_color run_consumable_label "
        "run_consumable_material run_machine_model run_machine_name source_link title urgent_reason"),
    "machines.MachineSession": "device_job_ref quote_snapshot",
    "machines.MachineUsageEntry": "contact_email contact_phone outcome requester_name title",
    "machines.ServiceRequestConsumableUsage": "attributes device_ref key name",
    "machines.ServiceRequestConsumption": "label",
    "machines.ServiceRequestFile": "content_type file_policy_name original_filename",
    "maintenance.Incident": "description location title",
    "maintenance.IssueReport": "description reporter_email reporter_name title",
    "maintenance.TechnicianContact": "channels email name phone telegram_handle",
    "makerspaces.GuardianConsent": "terms_version",
    "makerspaces.GuestPass": "entitlements waiver_version",
    "makerspaces.ImportedMember": "email external_number gstin name phone state_code",
    "makerspaces.LostFoundItem": "description found_location",
    "makerspaces.MakerspaceMembership": (
        "activated_actor_snapshot revoked_actor_snapshot verified_actor_snapshot waiver_version_accepted "
        "witnessed_actor_snapshot witnessed_waiver_version"),
    "makerspaces.MemberCard": (
        "number_text photo_consent_locale photo_consent_version photo_content_type photo_review_note "
        "printed_name revoked_reason verify_consent_version"),
    "makerspaces.MemberProfile": (
        "bio domains education github_username headline institution interests languages links skills"),
    "makerspaces.MemberProject": "description links subtitle tags title",
    "makerspaces.MembershipApplicationFile": "canonical_mime declared_mime question_id scan_status",
    "makerspaces.MembershipConsent": "notice_version purpose",
    "makerspaces.MembershipErasureRequest": "decision_note member_note told_by",
    "makerspaces.MembershipRecord": "gstin state_code",
    "makerspaces.MembershipRequest": (
        "application_answers application_schema changes_note charge_currency held_from_state hold_note "
        "invite_email vouch_code"),
    "makerspaces.MembershipTerm": "currency",
    "makerspaces.MinorProfile": "date_of_birth",
    "makerspaces.ModuleSettingsGrant": "module",
    "makerspaces.ProfileTimelineEntry": "description location organization title",
    "makerspaces.PublicHandle": "handle",
    "makerspaces.ShowcaseHide": "skill_key",
    "makerspaces.VolunteerCredit": "applied_renewal_currency currency",
    "makerspaces.VolunteerHourEntry": "description",
    "member_answers.MemberAnswer": "label question_key question_type value",
    "notifications.MemberNotificationPreference": "feature",
    "notifications.NotificationPreference": "category channels event_overrides quiet_hours",
    "operations.SavedView": "entity name state",
    "payments.Donation": "currency donor_email donor_name donor_note tax_receipt",
    "payments.DonationPledge": "currency donor_email donor_name",
    "payments.DonorTaxDetail": "address",
    "payments.EventPayeeRevision": "closure_reason_code country method template_key",
    "payments.EventPayoutEntry": "currency reason_code reference",
    "payments.EventPayoutObligation": "currency event_title_snapshot hold_reason_code",
    "payments.FinanceAttachment": (
        "canonical_mime closure_reason_code declared_mime error_code event_title_snapshot "
        "legal_hold_reason_code original_filename question_id scanner_version"),
    "payments.ManualSettlement": "currency reference",
    "payments.Payment": "currency method_label pricing_snapshot subject_label tax_snapshot",
    "payments.PaymentClaim": "currency decision_note reference",
    "payments.PaymentDispute": "currency provider provider_dispute_id provider_status reason",
    "payments.PaymentDocument": (
        "currency issuer lines number number_series payer_label payer_type settlement_method "
        "settlement_reference tax_breakdown"),
    "payments.PriceDiscount": "components domains name",
    "payments.Refund": "currency reference",
    "payments.RefundCase": "decision_note member_reason policy_snapshot",
    "shop.ShopOrder": "close_reason currency guest_email guest_name pickup_code pricing_snapshot",
    "shop.ShopOrderLine": "hsn_code label sku",
}
READABLE_TEXT = {label: frozenset(names.split()) for label, names in _READABLE.items()}
