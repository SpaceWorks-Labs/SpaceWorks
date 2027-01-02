import { lendingRefusalText } from "./lendingRefusals";

// `apps/hardware_requests/exceptions.py` maps `DepositRequired` to 409 `deposit_required`.
// The gate runs before the QR/evidence Hard Rules, so this is the FIRST thing a handover
// hits when `loan_deposit_blocks_issue` is on -- it deserves a sentence that says what to do,
// not the generic "Action failed". UI-EDIT-A: the copy (translated, built per call so it follows the active
// language) and every other lending refusal now live in `lendingRefusals.ts`.
export function issueErrorMessage(error: unknown, fallback?: string) {
  return lendingRefusalText(error, fallback);
}
