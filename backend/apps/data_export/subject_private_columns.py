"""Columns a person's own export leaves out, and rows it shortens, because they show somebody else.

A row about one person can still carry a staff note, a key, or another person's words. Each entry says why; the
export repeats the list to the person (``subject_left_out.left_out_report``).
"""

from django.utils.translation import gettext_noop

STAFF_NOTE = gettext_noop("A private staff note or reason. Ask the space if you want to know what it says.")
KEY = gettext_noop("A secret, a storage address or an internal check value. Copying it could let someone act as you.")
OTHER_PERSON = gettext_noop("It is about another person.")
TAX_OR_BANK = gettext_noop("A tax or bank number. It is stored encrypted and never written to a readable file; ask the space.")

_FILE_KEYS = "object_key staging_key final_version_id sha256"
_SCANNED_FILE_KEYS = f"{_FILE_KEYS} staging_version_id lease_token deletion_receipt scanner_policy"
_UPLOAD_KEYS = (f"{_FILE_KEYS} original_sha256 verification_key verification_version_id source_version_id source_etag "
                "multipart_upload_id manifest")

PRIVATE_COLUMNS = {
    "shop.ShopOrder": {KEY: "digest status_secret idempotency_key request_fingerprint"},
    "payments.Donation": {KEY: "access_secret"},
    "payments.DonationPledge": {KEY: "manage_secret idempotency_key request_fingerprint"},
    "payments.DonorTaxDetail": {TAX_OR_BANK: "pan"},
    "payments.PaymentClaim": {STAFF_NOTE: "decision_note"},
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
    "maintenance.Incident": {STAFF_NOTE: "resolution_note", OTHER_PERSON: "involved_note"},
    "makerspaces.ImportedMember": {STAFF_NOTE: "staff_notes"},
    "makerspaces.LostFoundItem": {STAFF_NOTE: "details disposal_note"},
    "makerspaces.MembershipRecord": {STAFF_NOTE: "staff_notes"},
    "makerspaces.MembershipTermStatusEvent": {STAFF_NOTE: "reason"},
    "makerspaces.ShowcaseHide": {STAFF_NOTE: "reason"},
}
_HIDDEN = {label: frozenset(" ".join(groups.values()).split()) for label, groups in PRIVATE_COLUMNS.items()}

# A sponsor learns that something happened to their guest, not what was written about it.
SPONSOR_ROW = frozenset({"id", "makerspace", "kind", "status", "occurred_at", "sponsor_user"})
_CLAIM_REQUEST = frozenset({"claim_requested_at", "claim_note"})
_COLLECTION = frozenset({"claimed_by_name", "claimed_at"})


def hidden_columns(label, row, subject_ids):
    """Columns of this row that must not reach the person asking."""
    hidden = _HIDDEN.get(label, frozenset())
    if label == "maintenance.Incident" and row.involved_user_id not in subject_ids:
        return hidden | {field.name for field in row._meta.concrete_fields} - SPONSOR_ROW
    if label == "makerspaces.LostFoundItem":
        # One item can be claimed by one person and handed to another; each sees only their own part.
        if row.claim_requested_by_id not in subject_ids:
            hidden = hidden | _CLAIM_REQUEST
        if row.claimed_by_id not in subject_ids:
            hidden = hidden | _COLLECTION
    return hidden
