import { t } from "@lingui/core/macro";

/** Translated wording for a payout obligation `state`. */
export function payoutStateLabel(state: string): string {
  switch (state) {
    case "open": return t`Open`;
    case "settled": return t`Settled`;
    case "cancelled": return t`Cancelled`;
    default: return state.replace(/_/g, " ");
  }
}

/** Translated wording for a payout obligation `eligibility_status`. */
export function payoutEligibilityLabel(status: string): string {
  switch (status) {
    case "eligible": return t`Eligible`;
    case "held": return t`Held`;
    case "needs_acknowledgement": return t`Needs acknowledgement`;
    default: return status.replace(/_/g, " ");
  }
}

/** Translated wording for a finance attachment `state` (backend `event_payouts/attachment_models.py`). */
export function attachmentStateLabel(state: string): string {
  return ({
    initiated: t`Upload started`, uploaded: t`Uploaded`, validating: t`Being checked`, ready: t`Ready`,
    attached: t`Attached`, failed: t`Failed`, expired: t`Expired`, deleting: t`Being deleted`, deleted: t`Deleted`,
  } as Record<string, string>)[state] ?? state.replace(/_/g, " ");
}

/** Translated wording for a decision revision `kind`. */
export function decisionKindLabel(kind: string): string {
  return kind === "decision" ? t`Decision` : kind === "cancellation" ? t`Cancellation` : kind.replace(/_/g, " ");
}

/** A finance hold line, "Eligibility hold" or "Retention hold". */
export function holdKindLabel(kind: string): string {
  return kind === "eligibility" ? t`Eligibility hold` : kind === "retention" ? t`Retention hold` : t`Hold`;
}

/** A staff-entered reason code (lowercase letters, digits and underscores), shown as typed with spaces. */
export function reasonCodeText(code: string): string {
  return code.replace(/_/g, " ");
}

/** Translated label for a reason code the server offers (backend `event_payouts/reason_codes.py`). */
export function reasonCodeLabel(code: string): string {
  return ({
    claim_withdrawn: t`Claim withdrawn`, duplicate_obligation: t`Duplicate obligation`, decision_reversed: t`Decision reversed`,
    budget_closed: t`Budget closed`, not_payable: t`Not payable`, evidence_missing: t`Evidence missing`,
    eligibility_review: t`Eligibility under review`, dispute_open: t`Dispute open`, legal_retention: t`Legal retention`,
    audit_request: t`Audit request`, evidence_received: t`Evidence received`, review_complete: t`Review complete`,
    dispute_resolved: t`Dispute resolved`, retention_ended: t`Retention period ended`, placed_in_error: t`Placed in error`,
    evidence_reviewed: t`Evidence reviewed`, attendance_corrected: t`Attendance corrected`, project_corrected: t`Project corrected`,
    routing_confirmed: t`Routing confirmed`, owner_confirmed: t`Confirmed with the owner`, routing_mismatch: t`Routing does not match`,
    name_mismatch: t`Name does not match`, unsupported_method: t`Method not supported`, incomplete_details: t`Details incomplete`,
    paid_by_other_method: t`Paid by another method`, paid_by_third_party: t`Paid by a third party`, amount_typo: t`Amount typed wrongly`,
    reference_typo: t`Reference typed wrongly`, date_typo: t`Date typed wrongly`, method_typo: t`Method chosen wrongly`,
    duplicate_record: t`Duplicate record`, recorded_in_error: t`Recorded in error`, routing_review: t`Routing review`,
    payment_in_progress: t`Payment in progress`, owner_request: t`Owner request`, audit_check: t`Audit check`,
  } as Record<string, string>)[code] ?? reasonCodeText(code);
}

/** Translated label for a field in frozen payout decision or eligibility evidence. */
export function evidenceFieldLabel(key: string): string {
  return ({
    schema_version: t`Format version`, source: t`Source`, claim_uuid: t`Claim reference`, claim_revision: t`Claim revision`,
    decision_uuid: t`Decision reference`, decision_sequence: t`Decision number`, decision: t`Decision`, outcome: t`Outcome`,
    decided_at: t`Decided at`, actor_id: t`Decided by (user ID)`, reason_code: t`Reason code`, reason: t`Reason`,
    award: t`Award`, uuid: t`Reference`, cap_minor: t`Cap (minor units)`, currency: t`Currency`,
    policy_revision: t`Policy revision`, rule_revision: t`Rule revision`, applied_rules: t`Applied rules`,
    category_caps: t`Category caps`, totals: t`Totals`, claimed_minor: t`Claimed (minor units)`,
    eligible_minor: t`Eligible (minor units)`, approved_minor: t`Approved (minor units)`, lines: t`Expense lines`,
    line_uuid: t`Line reference`, category: t`Category`, expense_date: t`Expense date`, vendor: t`Vendor`,
    description: t`Description`, traveller: t`Traveller`, original_amount_minor: t`Original amount (minor units)`,
    original_currency: t`Original currency`, original_exponent: t`Original currency decimals`, fx_rate: t`Exchange rate`,
    rate_date: t`Rate date`, rate_source: t`Rate source`, source_note: t`Source note`, target_exponent: t`Currency decimals`,
    converted_minor: t`Converted (minor units)`, limits: t`Limits`, rounding: t`Rounding`, receipt: t`Receipt`,
    attachment_id: t`Attachment ID`, generation: t`File version`, sha256: t`File checksum`, total_minor: t`Receipt total (minor units)`,
    receipt_use_id: t`Receipt use ID`, receipt_use_version: t`Receipt use version`, allocation_minor: t`Allocated (minor units)`,
    override_uuid: t`Override reference`, override_allocation: t`Override allocation`, override_reason_code: t`Override reason code`,
    override_reason: t`Override reason`, eligibility: t`Eligibility`, registration_id: t`Registration ID`,
    attendance_revision: t`Attendance revision`, checkin_event_id: t`Check-in record ID`, correction_watermark: t`Corrections applied through`,
    attestation_uuid: t`Attestation reference`, project_snapshot_ref: t`Project snapshot`, core_eligibility_revision: t`Eligibility revision`,
  } as Record<string, string>)[key] ?? key.replace(/_/g, " ");
}
