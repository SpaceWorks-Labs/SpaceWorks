import { t } from "@lingui/core/macro";
import { StructuredApiError } from "../../lib/api/errors";
import { eligibilityMessage, refusalCode } from "../../lib/eligibilityCopy";

/**
 * UI-EDIT-A 1.0.0 (decision 1121): the lending workflow's typed refusals (`hardware_requests/exceptions.py`,
 * `renewal_workflow.py`, `inventory/availability_loan_limits.py`) in plain staff language with the next step. The server's
 * `detail` for these is English-only, so a code we know never shows it. Anything else keeps the error's own message.
 */
export function lendingRefusalText(error: unknown, fallback = ""): string {
  switch (refusalCode(error)) {
    case "invalid_transition": return t`This has already moved on: someone else may have acted on it. The list has been refreshed; check its current status.`;
    case "deposit_required": return t`The loan deposit for this request has not been paid. Issue is refused until the deposit is settled: collect it or mark it paid in Payments, then retry the issue.`;
    case "box_unavailable": return t`That box is already out on another loan. Scan or choose a different box.`;
    case "box_validation_error": return t`That box code isn't recognised, or the box is inactive. Scan the box label again or choose another box.`;
    case "evidence_not_uploaded": return t`The photo hasn't finished uploading. Upload the photo again, then confirm.`;
    case "evidence_storage_unavailable": return t`Photo storage can't be reached right now, so nothing was saved. Try again in a moment.`;
    case "idempotency_key_reused": return t`The handout you confirmed first was recorded although its answer was lost. Find it in the On loan list. To hand out what is on this form as well, confirm again.`;
    case "insufficient_stock": return t`There isn't enough stock on the shelf for this. Lower the quantity, or check the item's stock first.`;
    case "requester_blocked": return t`This borrower is blocked from borrowing here. Review their access before handing anything over.`;
    case "lending_rules": return t`The borrower doesn't meet the lending rules. Someone who manages members can check.`;
    case "presence_required": return t`The borrower is not checked in. They can check in on their own phone in their member area, or someone who manages members can check them in under Members. Then confirm again.`;
    case "membership_paused": return t`The borrower's membership is paused in this space. Resume it under Members, in the member's terms, then confirm again.`;
    case "loan_limit": return t`This borrower already has as many loans as the space allows. Record a return first, or raise the limit in loan settings.`;
    case "item_limit": return t`This would give the borrower more items than the space allows. Hand over fewer items, or raise the limit in loan settings.`;
  }
  return error instanceof Error ? error.message : fallback || t`Something went wrong. Try again.`;
}

/** A refused direct handout, for the staff member at the desk. The member's own sentence ("check in first") would send the
 *  wrong person to check in, so that code uses the staff sentence. */
export function handoutRefusalText(error: unknown): string {
  return ["presence_required", "membership_paused"].includes(refusalCode(error) ?? "") ? lendingRefusalText(error) : eligibilityMessage(error) ?? lendingRefusalText(error);
}

/** Staff renewals (renewal_workflow.py); the member-voiced copy for the same codes lives in eligibilityCopy. */
export function renewalRefusalText(error: unknown): string {
  switch (refusalCode(error)) {
    case "loan_not_active":return t`Only a loan that is out with a due date can be renewed.`;
    case "renewals_off": return t`Loan renewals are switched off in this space. Change the due date instead.`;
    case "renewal_limit": return t`This loan has reached its renewal limit. Change the due date instead, or ask for the items back.`;
    case "request_waiting": return t`Another borrower is waiting for an item in this loan, so it can't be renewed.`;
    case "borrower_restricted": return t`The borrower is inactive or restricted, so the loan can't be renewed.`;
    case "membership_required": case "membership_inactive": case "membership_lapsed": return t`The borrower's membership isn't active, so the loan can't be renewed.`;
    case "due_date_out_of_range": return t`The renewed due date would be too far ahead. Set the due date by hand instead.`;
  }
  return lendingRefusalText(error);
}

/** A refusal that means the screen is out of date: refresh the queues, and retrying the same action can't help. */
export function isStaleLendingConflict(error: unknown): boolean {
  return error instanceof StructuredApiError && error.status === 409 && error.code === "invalid_transition";
}
