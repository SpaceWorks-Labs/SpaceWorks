"""Columns of a person's rows that their file does not copy at all, and why.

``subject_private_columns`` hides columns that would otherwise be copied. This list is about the rest: every column of
an exported row is copied, hidden there, or named here, so a new column cannot be left out in silence. The file
repeats the list to the person (``subject_left_out.left_out_report``).
"""

from django.utils.translation import gettext_noop

from .subject_private_columns import KEY, MIXED_TEXT, OTHER_PERSON, STAFF_NOTE

TECHNICAL = gettext_noop("Numbers and states the system works with, such as links between records, retries and "
                         "provider references. They say nothing about you that is missing from this file.")
MAIL_TEXT = gettext_noop("The text of e-mails. It can hold a sign-in code or link, or name other people. Your mailbox "
                         "has the e-mails sent to you.")
REPEATED = gettext_noop("The same value is in this file under another name.")

#: Links to the person or their space, and the row's own number: never worth a line in the file.
PLUMBING = frozenset("id makerspace user member actor subject recipient target_user billed_member invited_by".split())

NOT_COPIED = {
    "accounts.DeviceGrant": {
        TECHNICAL: "registration authority staff_makerspace_id event_id credential_generation environment",
        KEY: "signing_identity attestation_subject_fingerprint attestation_key_id attestation_public_key attested_at"},
    "accounts.KnownDevice": {KEY: "device_hmac"},
    "accounts.KnownNetwork": {KEY: "prefix_hmac"},
    "accounts.PlatformPiiAccessGrant": {STAFF_NOTE: "close_reason"},
    "accounts.SecurityAlert": {
        KEY: "nonce_digest", TECHNICAL: "expires_at delivery_state attempt_id delivery_attempts delivery_retry_at"},
    "accounts.SocialIdentity": {KEY: "provider_sub"},
    "accounts.User": {
        KEY: "password deletion_email_ciphertext deletion_username",
        TECHNICAL: "is_superuser is_staff staff_makerspace role retired_at merged_into merged_at credential_generation "
                   "purge_started_at account_purged_at must_change_password is_tenant_dump_stub",
        REPEATED: "phone_e164"},
    "accounts.WebAuthnCredential": {KEY: "credential_id public_key sign_count transports aaguid backed_up rp_id"},
    "accounts.WebSessionActivityDay": {KEY: "session_hash"},
    "accounts.DeviceActivityDay": {TECHNICAL: "grant"},
    "apiclients.OAuthConsent": {TECHNICAL: "mfa_claims"},
    "apiclients.PersonalAccessToken": {KEY: "lookup token_digest", TECHNICAL: "mfa_claims"},
    "bookings.Booking": {KEY: "checkin_token public_token"},
    "bookings.BookingBroadcastDelivery": {TECHNICAL: "outbox"},
    "bookings.BookingOrganizationLink": {TECHNICAL: "organization"},
    "card_designs.CardHolderExtras": {TECHNICAL: "member_card programme_card event_card staff_card"},
    "devices.AdapterAccessLog": {TECHNICAL: "binding session_id_snapshot operation_id", KEY: "intent_sha256"},
    "events.EventAttendanceCertificate": {KEY: "render_token"},
    "events.EventBroadcastDelivery": {TECHNICAL: "outbox"},
    "events.EventContributorRequirementCompletion": {
        KEY: "requirements_sha256", TECHNICAL: "version posting reference_id"},
    "events.EventMemberCard": {KEY: "public_id"},
    "events.EventMemberPresentation": {TECHNICAL: "selected_profile selected_membership"},
    "events.EventRegistration": {KEY: "checkin_token email_exact_hash email_hash_generation"},
    "events.EventSpeaker": {TECHNICAL: "section", KEY: "claim_token_digest claim_expires_at"},
    "events.HackathonParticipantAsset": {TECHNICAL: "claim upload_not_after"},
    "events.MentorAttentionPreference": {TECHNICAL: "version"},
    "events.SubmissionAsset": {TECHNICAL: "claim upload_not_after"},
    "evidence.EvidenceObjectRetentionState": {KEY: "claim_token"},
    "forms_quiz.QuizAttempt": {KEY: "operation_id operation_digest"},
    "hardware_requests.HardwareRequest": {
        KEY: "public_token submission_key_fingerprint submission_payload_fingerprint",
        TECHNICAL: "return_reminder_retry_at"},
    "hardware_requests.ReturnEvent": {KEY: "direct_operation_key direct_operation_digest"},
    "hosting_requests.HostingRequest": {
        OTHER_PERSON: "requested_kind source inviter_kind applicant_name applicant_email applicant_phone space_name "
                      "proposed_slug location space_website_url description expected_members organization_choice "
                      "new_organization_name verified_at decided_at withdrawn_at redacted_at rejection_reason "
                      "changes_note changes_requested_at created_makerspace updated_at",
        KEY: "invite_token_digest access_token_digest",
        TECHNICAL: "inviter_makerspace inviter_organization invite_expires_at verification_expires_at"},
    "integrations.EmailLog": {
        MAIL_TEXT: "subject text_body html_body",
        TECHNICAL: "source_kind source_id source_metadata stream audience provider_source provider_message_id "
                   "connection_kind error attempts retry_generation email_retry_at email_retryable provider_name "
                   "provider_recipient_hash provider_delivery_status updated_at lease_token"},
    "integrations.MessagingConsent": {TECHNICAL: "sender_key configuration_generation endpoint lifted_suppression_id"},
    "integrations.MessagingDelivery": {
        TECHNICAL: "event_key scope source_type source_id sender_key provider provider_source provider_message_id "
                   "recipient_alias_hash recipient_phone_hash template_name segments max_attempts next_attempt_at "
                   "lease_token lease_until quota_reserved_at"},
    "integrations.NotificationDelivery": {
        TECHNICAL: "endpoint target_key integration_generation integration_identity sender_key provider_source "
                   "credential_version recipient_phone_hash recipient_alias_hash estimated_segments billed_segments "
                   "quota_reserved_at historical single_route provider_id retryable claim_until"},
    "integrations.NotificationEndpoint": {
        KEY: "identity_digest", TECHNICAL: "configuration integration_identity integration_generation"},
    "integrations.NotificationEnvelope": {
        MIXED_TEXT: "context", TECHNICAL: "subject_type subject_id routing_snapshot dedup_key mandatory"},
    "integrations.PushDeliveryAttempt": {TECHNICAL: "delivery_log push_device lease_token lease_until last_error"},
    "machines.MachineServiceRequest": {
        KEY: "public_token submission_key_fingerprint submission_payload_fingerprint",
        TECHNICAL: "legacy_print_request_id"},
    "machines.MachineUsageEntry": {TECHNICAL: "legacy_manual_print_log_id"},
    "machines.ServiceRequestFile": {TECHNICAL: "legacy_print_request_file_id"},
    "makerspaces.PendingImportedMembership": {
        STAFF_NOTE: "revocation_reason unresolved_reason",
        OTHER_PERSON: "verified_actor_snapshot activated_actor_snapshot revoked_actor_snapshot "
                      "witnessed_actor_snapshot",
        TECHNICAL: "accepted_waiver witnessed_waiver source_membership_id adopted_membership"},
    "makerspaces.PublicHandleRedirect": {TECHNICAL: "profile organization"},
    "notifications.MemberPushDelivery": {
        TECHNICAL: "envelope_delivery inbox_row push_device lease_token lease_until retryable last_error"},
    "notifications.NotificationInboxRow": {TECHNICAL: "event_key scope"},
    "organizations.OrganizationLeaveReceipt": {TECHNICAL: "operation_id expected_version"},
    "organizations.OrganizationMembership": {TECHNICAL: "updated_at"},
    "payments.Payment": {
        KEY: "checkout_url stripe_checkout_url",
        TECHNICAL: "external_order_id external_payment_id stripe_connected_account_id stripe_checkout_session_id "
                   "stripe_checkout_session_expired_at stripe_payment_intent_id"},
    "payments.Refund": {
        KEY: "request_key_hash",
        TECHNICAL: "external_refund_id dispatch_requested dispatch_attempted_at first_sent_at last_sent_at "
                   "not_found_at"},
    "tenant_migration.ImportIdentityDecision": {TECHNICAL: "job source_user_id updated_at"},
}


def not_copied():
    """``(model label, reason, columns)``, like ``subject_private_columns.withheld``."""
    for label, groups in NOT_COPIED.items():
        yield from ((label, reason, names.split()) for reason, names in groups.items())
