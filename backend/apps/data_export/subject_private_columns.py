"""Columns a person's own export leaves out, and rows it shortens, because they show somebody else.

A row about one person can still carry a staff note, a key, or another person's words. Each entry says why; the
export repeats the list to the person (``subject_left_out.left_out_report``).
"""

from django.utils.translation import gettext_noop

from apps.integrations.notification_written_for import own_envelope_text, own_inbox_text

STAFF_NOTE = gettext_noop("Staff can write notes or reasons here. This file does not show their text. The space's privacy "
                          "contact handles requests for it.")
KEY = gettext_noop("A secret, a storage address or an internal check value. Copying it could let someone act as you.")
OTHER_PERSON = gettext_noop("It is about another person.")
MIXED_TEXT = gettext_noop("Free text that can name other people.")
GUARDIAN = gettext_noop("Your guardian's own details. This file only says that a guardian is recorded.")
OWN_WORDS_ONLY = gettext_noop("In this file only when you are the person who wrote it or whom it names.")
TAX_OR_BANK = gettext_noop("A tax or bank number. It is stored encrypted and never written to a readable file; ask the space.")

STAFF_TEXT = gettext_noop("In this file only when the text was written for you. Text written for staff can name other people. "
                          "For some older messages it is not recorded who the text was written for, so it is left out.")
NOT_SENT = gettext_noop("A decision that has not been sent yet. It is in this file once it is sent.")

_FILE_KEYS = "object_key staging_key final_version_id sha256"
_SCANNED_FILE_KEYS = f"{_FILE_KEYS} staging_version_id lease_token deletion_receipt scanner_policy"
_UPLOAD_KEYS = (f"{_FILE_KEYS} original_sha256 verification_key verification_version_id source_version_id source_etag "
                "multipart_upload_id manifest")

PRIVATE_COLUMNS = {
    "shop.ShopOrder": {KEY: "digest status_secret idempotency_key request_fingerprint"},
    "payments.Donation": {KEY: "access_secret"},
    "payments.DonationPledge": {KEY: "manage_secret idempotency_key request_fingerprint"},
    "payments.DonorTaxDetail": {TAX_OR_BANK: "pan"},
    "payments.PaymentDocument": {KEY: "branding_logo_key branding_logo_sha256"},
    "payments.EventPayeeRevision": {TAX_OR_BANK: "details"},
    "payments.EventPayoutObligation": {STAFF_NOTE: "eligibility_evidence"},
    "payments.EventPayoutEntry": {KEY: "command_digest chain_uuid operation_id"},
    "payments.FinanceAttachment": {KEY: _SCANNED_FILE_KEYS},
    "events.EventOrder": {KEY: "digest"},
    "events.EventOrderSeat": {KEY: "claim_token_digest"},
    "events.EventTicketTransfer": {KEY: "token_digest", OTHER_PERSON: "to_email"},
    "events.EventVenueFee": {STAFF_NOTE: "last_charge_error charge_attempts charge_retry_blocked"},
    "events.EventCrewMember": {STAFF_NOTE: "staff_hidden"},
    "events.EventRoleAssignment": {STAFF_NOTE: "application_notes"},
    "events.EventRoleAnswerRevision": {STAFF_NOTE: "reason"},
    "events.EventHelpRequest": {KEY: "claim_uuid dedup_key"},
    "events.HackathonApplication": {STAFF_NOTE: "admission_draft"},
    "events.HackathonParticipantAsset": {KEY: _UPLOAD_KEYS},
    "events.HackathonTeamException": {KEY: "roster_hash"},
    "events.ParticipantSponsorResumeConsent": {KEY: "asset_sha256"},
    "events.PeoplesChoiceVote": {KEY: "handle"},
    "events.StageFormAsset": {KEY: _SCANNED_FILE_KEYS},
    "events.StageFormAssignment": {STAFF_NOTE: "extension_reason reassignment_reason cancellation_reason"},
    "event_reimbursements.GrantRequest": {STAFF_NOTE: "reason eligibility_snapshot"},
    "event_reimbursements.GrantAward": {STAFF_NOTE: "note calculation_snapshot"},
    "event_reimbursements.ReimbursementClaim": {STAFF_NOTE: "extension_reason"},
    "event_reimbursements.ClaimDecision": {STAFF_NOTE: "reason project_snapshot_ref"},
    "event_reimbursements.ClaimAttendanceAttestation": {STAFF_NOTE: "note venue_evidence_refs"},
    "inventory.EquipmentConsumableUseReceipt": {KEY: "operation_id payload_sha256 intent_snapshot"},
    "machines.MachineSession": {KEY: "quote_digest"},
    "machines.MachineSessionAmendment": {STAFF_NOTE: "reason"},
    "maintenance.IssueReport": {
        STAFF_NOTE: "priority work_order resolution quote_state quote_amount quote_currency quote_note quote_contact "
                    "payout_entry"},
    "maintenance.TechnicianContact": {STAFF_NOTE: "notes", KEY: "opt_in_digest telegram_chat_id"},
    # Title, description and place are the reporter's words: ``subject_people_roles.PARTS`` gives them to the reporter.
    "maintenance.Incident": {STAFF_NOTE: "resolution_note", OTHER_PERSON: "involved_note"},
    "accounts.User": {STAFF_NOTE: "restriction_reason"},
    "bookings.BookingIssue": {STAFF_NOTE: "resolution_note"},
    "event_reimbursements.ClaimLine": {KEY: "receipt_hash"},
    "event_reimbursements.ClaimLineDecision": {STAFF_NOTE: "reason"},
    "events.ApplicationDecision": {STAFF_NOTE: "review_override_code active_draft"},
    "events.EventAttendanceCertificate": {KEY: "object_key sha256"},
    "events.HackathonPrizeClaim": {TAX_OR_BANK: "details pan"},
    "events.SponsorResumeConsentHistory": {KEY: "asset_sha256"},
    "events.SubmissionAsset": {KEY: _UPLOAD_KEYS},
    "events.EventCheckInEvent": {KEY: "intent_sha256"},
    "evidence.EvidencePhoto": {KEY: "object_key"},
    "evidence.EvidenceObjectRetentionState": {KEY: "last_error"},
    "devices.PrinterJob": {KEY: "report_sha256"},
    "hardware_requests.HardwareRequest": {
        KEY: "anonymous_idempotency_key_fingerprint anonymous_payload_fingerprint"},
    "inventory.EquipmentProposalReceipt": {KEY: "operation_id payload_sha256 intent_snapshot"},
    "makerspaces.GuardianConsent": {KEY: "operation_id"},
    "makerspaces.MemberProfile": {KEY: "avatar_key"},
    "makerspaces.MemberProject": {KEY: "image_key"},
    "hardware_requests.PublicProblemReport": {STAFF_NOTE: "triage_note"},
    # Staff write it when they take a loan back. The borrower's own words are in ``ReturnEvent.remark``.
    "hardware_requests.PublicToolLoan": {STAFF_NOTE: "return_notes"},
    "hardware_requests.RequesterAccountability": {STAFF_NOTE: "description"},
    "integrations.MessagingDelivery": {MIXED_TEXT: "context"},
    "machines.CertificationGrant": {STAFF_NOTE: "notes"},
    "machines.GuestCertificationGrant": {STAFF_NOTE: "notes"},
    "machines.MachineAccessGrant": {STAFF_NOTE: "note"},
    "machines.MachineServiceRequest": {KEY: "quote_digest"},
    "machines.ServiceRequestFile": {KEY: "object_key"},
    "makerspaces.GuestPass": {STAFF_NOTE: "revoked_reason", KEY: "operation_id issuing_intent"},
    "makerspaces.MakerspaceMembership": {STAFF_NOTE: "revocation_reason"},
    "makerspaces.MemberCard": {STAFF_NOTE: "revoked_note", KEY: "photo_object_key"},
    "makerspaces.MembershipApplicationFile": {KEY: "object_key sha256"},
    "makerspaces.MembershipFreeze": {STAFF_NOTE: "reason"},
    "makerspaces.MembershipRequest": {STAFF_NOTE: "decision_note"},
    "makerspaces.VolunteerCredit": {STAFF_NOTE: "void_reason"},
    "makerspaces.VolunteerHourEntry": {STAFF_NOTE: "review_note"},
    "payments.Refund": {STAFF_NOTE: "reason", KEY: "capture_payment_key"},
    "makerspaces.ImportedMember": {STAFF_NOTE: "staff_notes"},
    "makerspaces.LostFoundItem": {STAFF_NOTE: "details disposal_note"},
    "makerspaces.MembershipRecord": {STAFF_NOTE: "staff_notes"},
    "makerspaces.MembershipTermStatusEvent": {STAFF_NOTE: "reason"},
    "makerspaces.ShowcaseHide": {STAFF_NOTE: "reason"},
}
_HIDDEN = {label: frozenset(" ".join(groups.values()).split()) for label, groups in PRIVATE_COLUMNS.items()}

# Words or a name that belong to one person of the row: ``{model: {whose they are: (reason, columns)}}``.
AUTHORED = {
    "bookings.BookingDepartureEvent": {"actor": (STAFF_NOTE, "remark")},
    "hardware_requests.HardwareRequest": {"issued_by": (STAFF_NOTE, "issue_remark")},
    "hardware_requests.ReturnEvent": {"actor": (STAFF_NOTE, "remark")},
    "machines.MachineServiceRequest": {"collected_by": (OWN_WORDS_ONLY, "collected_by_name")},
    "machines.MachineUsageEntry": {"logged_by": (STAFF_NOTE, "note reason")},
    "machines.SupervisedUse": {"instructor": (STAFF_NOTE, "note")},
    # One item can be claimed by one person and handed to another; each sees only their own part.
    "makerspaces.LostFoundItem": {"claim_requested_by": (OWN_WORDS_ONLY, "claim_requested_at claim_note"),
                                  "claimed_by": (OWN_WORDS_ONLY, "claimed_by_name claimed_at")},
    # A guardian signs with their own name; the child's file only says that a consent exists.
    "makerspaces.GuardianConsent": {"guardian_user": (GUARDIAN, "signed_name")},
    "makerspaces.MinorProfile": {"guardian_user": (GUARDIAN, "guardian_name guardian_email guardian_phone")},
}
# A staff member's messages describe the people they work for, so the file names the message, not its text.
MESSAGE = "integrations.NotificationEnvelope"
INBOX = "notifications.NotificationInboxRow"
_UNSENT = frozenset({"outcome", "reason_code", "stage", "sent_revision", "expected_subject_version", "batch"})


def hidden_columns(label, row, subject_ids):
    """Columns of this row that must not reach the person asking."""
    hidden = set(_HIDDEN.get(label, ()))
    for whose, (_reason, names) in AUTHORED.get(label, {}).items():
        if getattr(row, f"{whose}_id") not in subject_ids:
            hidden.update(names.split())
    if label == MESSAGE and not own_envelope_text(row):
        hidden.add("message_body")
    if label == INBOX and not own_inbox_text(row):
        hidden |= {"title", "summary"}
    if label == "events.ApplicationDecision" and row.sent_at is None:
        hidden |= _UNSENT  # nobody has been told yet
    return hidden


def withheld():
    """``(model label, reason, columns)`` for the list in the person's file."""
    for label, groups in PRIVATE_COLUMNS.items():
        yield from ((label, reason, names.split()) for reason, names in groups.items())
    for label, groups in AUTHORED.items():
        yield from ((label, reason, names.split()) for reason, names in groups.values())
    yield MESSAGE, STAFF_TEXT, ["message_body"]
    yield INBOX, STAFF_TEXT, ["title", "summary"]
    yield "events.ApplicationDecision", NOT_SENT, sorted(_UNSENT)
