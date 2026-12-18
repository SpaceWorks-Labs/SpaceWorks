"""Credential, provider-binding and regenerated-token Lane D field rules."""

from .tenant_dump_types import AuthorityDisposition as D
from .tenant_dump_types import authority
from .tenant_dump_authority_devices import DEVICE_AUTHORITY_ENTRIES
from .tenant_dump_authority_7c import LABEL_AUTHORITY_ENTRIES
from .tenant_dump_authority_loans import LOAN_AUTHORITY_ENTRIES


def _same(label, names, disposition, reason):
    return tuple(
        ((label, name), authority(disposition, reason)) for name in names.split()
    )


SUPPLEMENTAL_AUTHORITY_ENTRIES = (
    *_same("makerspaces.Makerspace", "email_provider email_provider_config", D.RESET,
           "Target transport is reconfigured; source account credentials never travel."),
    *_same("integrations.NotificationMediaGrant", "id delivery document certificate storage_makerspace source_revision "
           "recipient_id_snapshot integration_generation integration_identity token_digest expires_at consumed_at", D.DROP,
           "Single-use source-local document disclosure authority never travels."),
    *_same("accounts.User", "account_restored_at", D.RESET,
           "Source legacy-session denial marker is irrelevant to target-issued sessions."),
    *_same("accounts.User", "purge_started_at", (D.PRESERVE, D.RESET),
           "Full archived identities retain the irreversible purge fence; shared inert stubs reset it."),
    *_same("accounts.User", "account_purged_at", (D.PRESERVE, D.RESET),
           "Full identities retain erasure; shared inert stubs reset lifecycle timestamps."),
    *_same("accounts.User", "deletion_email_ciphertext deletion_username", D.RESET,
           "Source erasure coordination snapshots are never portable."),
    *_same("accounts.User", "deletion_requested_at deletion_purge_after", (D.PRESERVE, D.RESET),
           "Full identities preserve account deletion; inert shared-user stubs reset its timestamps."),
    *_same("integrations.EmailLog", "source_kind source_id source_metadata", D.DROP, "Source delivery identity is omitted telemetry."),
    *_same('bookings.BookableSpace',
           'buffer_before_minutes buffer_after_minutes cancellation_cutoff_hours pass_template', D.PRESERVE,
           'Tenant booking windows and member cancellation policy travel under target module gates.'),
    *_same('events.Event', 'cancellation_cutoff_hours', D.PRESERVE,
           'The event cancellation deadline is a portable scheduling policy.'),
    *_same('events.Event', 'equipment_return_hours', D.PRESERVE,
           'The event equipment return window is a portable lending policy (decision 221b).'),
    *_same('events.EventSeries', 'cancellation_cutoff_hours', D.PRESERVE,
           'The recurring event cancellation deadline is a portable scheduling policy.'),
    *_same('makerspaces.Makerspace', 'event_reminder_lead_hours booking_reminder_lead_hours', D.PRESERVE,
           'Tenant reminder timing travels; target channel and recipient gates still apply.'),
    *_same("notifications.MemberNotificationPreference", "makerspace user feature channel enabled", D.PRESERVE,
           "Only carried tenant staff preferences travel; endpoints and channel credentials never do."),
    *_same("notifications.NotificationInboxRow", "makerspace user feature event event_key title summary link read_at", D.DROP,
           "Personal inbox delivery text and read telemetry are omitted from portable artifacts."),
    *_same("integrations.EmailSuppression", "makerspace address_hash reason created_by", D.DROP,
           "Deployment-keyed delivery suppression is re-established on the target."),
    *_same("integrations.EmailLog", "recipient feature retry_generation", D.DROP,
           "Email delivery state does not travel."),
    *_same("integrations.NotificationDeliveryLog", "retry_generation", D.DROP,
           "Retry generations are source delivery state."),
    *_same("integrations.EmailLog", "lease_token", D.DROP,
           "A delivery lease token is source-worker state and never travels."),
    *_same("integrations.NotificationDeliveryLog", "lease_token", D.DROP,
           "A delivery lease token is source-worker state and never travels."),
    *_same("integrations.NotificationDestination", "payload_version", D.PRESERVE,
           "An opted-in wire format grants no delivery authority; target destination activation remains separate."),
    *_same("makerspaces.MembershipTerm", "renewed_from", D.PRESERVE,
           "Renewal provenance travels through the remapped predecessor, preventing duplicate extensions."),
    *_same("makerspaces.MembershipPlan",
           "auto_renew reminder_days_before reminder_days_after", D.RESET,
           "Target staff opt in to automated renewal and lifecycle mail."),
    *_same("makerspaces.MembershipPlan", "renewal_open_days renewal_grace_days renewal_retries", D.PRESERVE,
           "Renewal timing is inert policy until target staff enable automation."),
    *_same("makerspaces.MembershipPlan", "payment_mode payment_instructions renewal_requires_approval renewal_reask_answers renewal_reask_photo renewal_extra_grace_days", D.PRESERVE,
           "Payment mode, hand-payment instructions and renewal conditions are inert plan policy."),
    *_same("makerspaces.MembershipPlan", "renew_into renewal_smart_group", D.RESET,
           "They name a plan or smart group by source id; target staff choose them again."),
    *_same("makerspaces.MembershipTerm", "renewal_held_at renewal_approved_at renewal_reasked_at", D.PRESERVE,
           "Historical stamps of a held renewal's approval and re-confirmation."),
    *_same("makerspaces.MembershipTerm", "renewal_attempts renewal_retry_at", D.RESET,
           "Checkout retries are source-local delivery coordination."),
    *_same("makerspaces.MembershipTerm", "grace_until renewal_covered_at renewal_credit_review_at", D.PRESERVE,
           "The source member's promised grace boundary travels as historical coverage."),
    *_same("makerspaces.MakerspaceMembership", "renewal_cancelled_at", D.PRESERVE,
           "A member's decision not to renew must survive migration."),
    *_same("payments.PaymentDocument", "id makerspace payment settlement refund reverses issued_by", D.PRESERVE,
           "Core financial document relations follow the imported ledger identities."),
    *_same("payments.PaymentDocument", "sequence number kind issuer payer_label payer_type lines amount currency settlement_method settlement_reference money_at issued_at tax_breakdown branding_logo_key branding_logo_sha256", D.PRESERVE,
           "Issued snapshots are immutable financial history."),
    *_same("payments.MakerspaceBillingSettings", "number_prefix legal_name address tax_id footer account_codes next_document_number bill_prefix next_bill_number payment_instructions", D.PRESERVE,
           "The numbering counter and billing presentation travel with issued documents; mail permissions do not."),
    *_same("operations.SavedView", "shared state", D.RESET,
           "Target publication and filter identifiers must be authorized anew."),
    *_same(
        "makerspaces.MakerspaceMembershipSettings",
        "join_mode vouch_replaces_approval", D.RESET,
        "Admission authority is authorized by target reviewers, never the source policy.",
    ),
    *_same("makerspaces.MakerspaceMembershipSettings", "join_order auto_approve auto_approval_conditions", D.RESET,
           "Who is approved automatically, and when the form is asked, is authorized by target reviewers."),
    *_same("makerspaces.MakerspaceMembershipSettings", "form_due_days", D.PRESERVE,
           "A form deadline length is inert policy until target staff enable request-first."),
    *_same("makerspaces.MembershipPlan", "join_order", D.RESET,
           "A plan's join-order override is chosen again by target staff."),
    *_same("makerspaces.MembershipRequest",
           "form_due_at form_completed_at form_reminded_at hold_until held_at held_from_state via_invite", D.PRESERVE,
           "Historical bookkeeping of the request; open requests are dropped on import."),
    *_same("makerspaces.MembershipRequest", "hold_note", D.PRESERVE,
           "A staff note the applicant already read, like the changes note."),
    *_same(
        "makerspaces.MembershipRequest", "admission_managed", D.RESET,
        "Imported application history cannot activate a membership after settlement.",
    ),
    *_same(
        "makerspaces.MembershipRequest", "application_answers", (D.PRESERVE, D.DROP),
        "Full tenant identities retain their answers; stub-linked personal answers do not travel.",
    ),
    *_same(
        "makerspaces.MembershipVouch", "voucher created_at expires_at", D.PRESERVE,
        "A vouch is historical accountability, never transferred admission authority.",
    ),
    *_same("payments.MakerspaceBillingSettings", "payment_terms_days", D.PRESERVE,
           "New-charge terms are tenant policy; imported charges keep their snapshotted due dates."),
    *_same("payments.MakerspaceBillingSettings", "reminder_days_before reminder_days_after max_reminders", D.RESET,
           "Automatic member mail requires target opt-in; a portable archive cannot enable reminders."),
    *_same("payments.Payment", "due_at", D.PRESERVE,
           "The original due date travels with the money owed."),
    *LOAN_AUTHORITY_ENTRIES,
    *_same(
        "machines.MakerspaceMachineTypePolicy",
        "id makerspace machine_type cert_reminder_days reminder_lead_days grace_days",
        D.PRESERVE,
        "Tenant/type timing preferences travel with remapped references; target-owned "
        "feature/channel gates and live recipient authority still control disclosure.",
    ),
    *_same(
        "maintenance.MaintenanceSchedule", "anchor", D.PRESERVE,
        "The recurrence preference travels; target-authorized completion alone advances it.",
    ),
    *_same(
        "makerspaces.Makerspace", "timezone country opening_hours", D.PRESERVE,
        "The tenant location and advisory wall-clock schedule travel unchanged.",
    ),
    *_same(
        "hardware_requests.ReplayCommand",
        "id makerspace station actor operator_lease_id station_session_id station_version "
        "client_command_id payload_fingerprint operation_kind operation_version aggregate_id "
        "sequence predecessor state claim_token claimed_at claim_attempts client_created_at "
        "expires_at created_at updated_at completed_at failure_code failure_detail "
        "subject_request subject_loan evidence result_request result_loan result_return_event "
        "resolution_code resolved_by resolved_at replacement_command",
        D.DROP,
        "Replay ownership and claims are source-local coordination and never travel.",
    ),
    *_same("makerspaces.Station", "created_by", D.RESET,
           "Source provisioning provenance cannot assign a target User."),
    *_same(
        "makerspaces.StationCredential",
        "id station public_token pin_digest pin_ciphertext version is_enabled rotated_at "
        "disabled_at created_at updated_at",
        D.DROP,
        "Live Station credentials never travel in a portable tenant archive.",
    ),
    *_same(
        "makerspaces.StationOperatorLease",
        "id makerspace station actor station_session_id station_version allowed_actions "
        "issued_at expires_at revoked_at",
        D.DROP,
        "Kiosk operator leases are live session authority and never travel.",
    ),
    *_same("makerspaces.StationSessionRevocation", "session_id station expires_at created_at", D.DROP,
           "Session revocations only deny source-local sessions that cannot travel."),
    *_same("bookings.Booking", "public_token", D.RESET,
           "Source booking bearer tokens are regenerated."),
    *_same("hardware_requests.HardwareRequest", "public_token", D.RESET,
           "Source lending status tokens are regenerated."),
    *_same("machines.MachineServiceRequest", "public_token", D.RESET,
           "Source machine-service status tokens are regenerated."),
    *_same(
        "payments.MakerspacePaymentSettings",
        "provider stripe_publishable_key stripe_secret_key stripe_webhook_secret "
        "connect_account_id connect_status connect_charges_enabled connect_payouts_enabled "
        "connect_account_assigned_at connect_status_updated_at razorpay_key_id "
        "razorpay_key_secret razorpay_webhook_secret",
        D.RESET,
        "Source provider selection, credentials and account bindings do not travel live.",
    ),
    *_same("payments.Payment", "status amount currency provider subject_type subject_id subject_label", D.PRESERVE,
           "Terminal payment history remains readable; pending payments refuse the build."),
    *_same(
        "payments.Payment",
        "via_makerspace external_order_id external_payment_id checkout_url stripe_provider "
        "stripe_connected_account_id stripe_application_fee_amount online_rail "
        "stripe_checkout_session_id stripe_checkout_url stripe_checkout_session_expired_at "
        "stripe_payment_intent_id",
        D.RESET,
        "Provider handles and cross-tenant routing cannot authorize target operations.",
    ),
    *_same(
        "payments.ManualSettlement",
        "method reference received_at amount currency",
        D.PRESERVE,
        "The cash book travels with the payments it explains: how and when money was "
        "taken is the space's own record, not a provider handle.",
    ),
    *_same("payments.Refund", "status amount currency provider reason method reference refunded_at capture_payment_key", D.PRESERVE,
           "Refund history remains readable alongside the payment it corrects."),
    *_same("payments.Refund", "external_refund_id", D.RESET,
           "Provider refund handles cannot authorize target operations."),
    *_same(
        "payments.RefundCase",
        "kind area reason_code due_amount policy_snapshot separate_capture status refund approved_amount decision_note decided_at",
        D.PRESERVE,
        "A refund entitlement travels with the ledger it explains; approving one still needs live "
        "target authority, and an online refund cannot reach a provider whose handles were reset.",
    ),
    *_same(
        "makerspaces.ModuleSettingsGrant", "module granted_at revoked_at", D.PRESERVE,
        "A settings grant confers nothing alone: it needs the module's manager action in the "
        "target, which an import never carries (imported staff are reduced to Member).",
    ),
    *_same(
        "makerspaces.ModuleSettingLock", "setting_key note created_at released_at", D.PRESERVE,
        "A Space Manager lock only narrows delegated edits; it is inert configuration.",
    ),
    *_same(
        "payments.RefundPolicy",
        "area plan full_before_minutes partial_before_minutes partial_percent full_within_days partial_mode "
        "cancellation_fee",
        D.PRESERVE,
        "Cancellation policy is inert configuration: it only computes an entitlement staff decide.",
    ),
    *_same(
        "makerspaces.MemberCard",
        "printed_name photo_object_key photo_content_type photo_size_bytes photo_consent_at "
        "photo_consent_version",
        (D.PRESERVE, D.DROP),
        "Full-user card identity travels; stub-linked identity content does not.",
    ),
    # Membership plans, terms and invitation requests (forward plan phase 6).
    *_same("makerspaces.InvitationRequest", "name email phone message", (D.PRESERVE, D.DROP),
           "A lead's contact details travel with a full tenant; stub-linked content does not."),
    *_same("makerspaces.InvitationRequest", "status", D.PRESERVE,
           "Whether a lead was invited or declined is honest history, not authority."),
    *_same("makerspaces.MembershipPlan", "is_active", D.PRESERVE,
           "Which plans a tenant still sells is its own pricing choice."),
    *_same("makerspaces.MembershipTerm", "status", D.PRESERVE,
           "Term history stays readable; it never changes membership authority."),
    # Abandoned-upload cleanup (forward plan phase 11): source policy and source
    # consumption proof never authorize an irreversible deletion on the target.
    *_same("evidence.EvidenceRetentionPolicy", "abandoned_upload_cleanup_enabled abandoned_upload_retention_days", D.RESET,
           "Irreversible abandoned-upload cleanup is target-owned policy."),
    *_same("evidence.EvidencePhoto", "consumption_state", D.RESET,
           "Imported photos are legacy-unknown: a source marker is not target cleanup proof."),
    *_same("makerspaces.Makerspace", "lapsed_members_cannot_borrow", D.PRESERVE,
           "A tenant's own borrowing rule for lapsed members, still bounded by target modules."),
    *DEVICE_AUTHORITY_ENTRIES,
    *LABEL_AUTHORITY_ENTRIES,
)
# Release-2 lanes compose their authority entries in `tenant_dump_authority_r2.py`.
from .tenant_dump_authority_r2 import lane_entries as _r2_lane_entries  # noqa: E402
SUPPLEMENTAL_AUTHORITY_ENTRIES += _r2_lane_entries(authority, D)
