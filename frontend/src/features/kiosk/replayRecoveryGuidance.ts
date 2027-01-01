import { t } from "@lingui/core/macro";

// Safe human guidance for every 9c failure, including refusals before a row exists. Built at call time so a
// language switch after load is honoured (persona-fx-lending F10); REPLAY_GUIDANCE keeps its name and keys.
const SERVER_GUIDANCE = (): Record<string, string> => ({
  rate_limited: t`Wait before retrying the same queued command.`,
  invalid_command: t`Load current work and capture a new handover with valid inputs.`,
  idempotency_conflict: t`Keep the original attempt. Capture a new command with a new identity.`,
  command_expired: t`Start a current operator shift, load the handover again and capture new evidence.`,
  clock_skew: t`Correct this browser's clock, then load current work and capture a new command.`,
  lease_expired: t`Start a new authenticated operator shift.`,
  station_revoked: t`Ask the space manager for the current enabled Station URL and PIN.`,
  session_mismatch: t`Unlock the current Station and start a new operator shift.`,
  feature_disabled: t`Ask the space manager to review the required handover feature before correcting online.`,
  module_disabled: t`Ask a Space Manager to turn this area back on before correcting online.`,
  permission_revoked: t`An operator with current permission must review and correct this handover.`,
  predecessor_missing: t`Inspect the preceding handover and load the current subject before starting a new command.`,
  predecessor_pending: t`Wait for the preceding command to finish, then retry the same queue.`,
  predecessor_failed: t`Review the preceding failure first. Correct each physical handover separately.`,
  evidence_missing: t`Check the upload connection. A correction requires a new uploaded photo.`,
  evidence_invalid: t`Take a new photo for a fresh correction; preserve the failed evidence.`,
  claim_in_progress: t`Wait for the other executor, then retry the same command.`,
  unsupported_operation_version: t`Refresh the application online and capture a new supported command.`,
  qr_revoked: t`Use the current active QR. Ask a manager to replace a revoked QR if needed.`,
  qr_mismatch: t`Verify the tool or box belongs to this handover and scan its current QR.`,
  request_state_changed: t`Review the current request. If another operator completed it, verify no change occurred here.`,
  loan_state_changed: t`Review the current loan. If already returned, verify no change occurred here.`,
  return_recorded_meanwhile: t({ id: "offline423.return_guidance", message: "Another return is recorded that this one did not include. If it is the same return, mark it as already entered. If it is another part, record it again." }),
  handout_recorded_meanwhile: t({ id: "offline423.handout_guidance", message: "A handout to this borrower was recorded while this one waited. Check what they have. If this handout is already recorded, close it as already entered. If it is not, hand it out online first, then close it." }),
  deposit_unsettled: t`Have authorized staff settle the blocking deposit before a new issue.`,
  presence_expired: t`Have the borrower establish current presence before correcting online.`,
  membership_required: t`Have authorized staff review the borrower's membership before correcting online.`,
  waiver_required: t`Have the borrower accept the current waiver before correcting online.`,
  requester_blocked: t`The borrower's account is restricted. Ask a Space Manager to review it before recording this handover online.`,
  overdue_block: t`The borrower has an overdue loan. Record its return first, then record this handover online.`,
  lending_rules: t`The borrower doesn't meet the lending rules. Someone who manages members can check before recording this handover online.`,
  eligibility_refused: t`The borrower does not meet the lending rules for an item. Someone who manages members can check before recording this handover online.`,
  minor_refused: t`The rules for people under age are not met. Someone who manages members can check before recording this handover online.`,
  event_only_product: t`An item on this handover is lent only through an event. Record it through the event.`,
  box_scan_required: t`Assign and scan the current box before capturing a new issue.`,
  box_mismatch: t`Verify the assigned box is available and belongs to this handover.`,
  inventory_unavailable: t`Review current inventory availability before a new handover.`,
  storage_unavailable: t`Reconnect to evidence storage and retry the same queued command.`,
  server_unavailable: t`Reconnect to the server and retry the same queued command.`,
  target_missing: t`Load a handover that still exists in this makerspace.`,
  domain_invalid: t`Review the current handover details and capture a valid correction online.`,
});

export const REPLAY_GUIDANCE: Record<string, string> = Object.defineProperties({}, Object.fromEntries(
  Object.keys(SERVER_GUIDANCE()).map(code => [code, { enumerable: true, get: () => SERVER_GUIDANCE()[code] }])));

/** Refused because something was recorded already: it is closed as "already entered", never just run again. */
export const recordedMeanwhile = (code: string | null | undefined) =>
  code === "return_recorded_meanwhile" || code === "handout_recorded_meanwhile";

export const alreadyEnteredLabel = () => t({ id: "offline423.already", message: "Already entered" });

/** What confirming "already entered" says, per kind (offline-423 M4). */
export const alreadyEnteredConfirm = (code: string | null) => code === "handout_recorded_meanwhile"
  ? t({ id: "offline423.already_handout_confirm", message: "Check what this borrower has. Confirm once this handout is recorded online, whether it was entered before or you handed it out just now. The queued entry is cleared and nothing else is recorded." })
  : t({ id: "offline423.already_confirm", message: "Confirm that the entry above is this same return. The queued entry is cleared and nothing else is recorded. Its photo stays with this record." });

/** A short reason a handover failed, for list titles; never the raw code (persona-fx-lending F10). */
export function replayFailureLabel(code: string | null): string {
  switch (code) {
    case "qr_revoked": case "qr_mismatch": return t`Wrong or retired QR label`;
    case "request_state_changed": return t`The request changed meanwhile`;
    case "return_recorded_meanwhile": return t({ id: "offline423.return_label", message: "Another return was recorded meanwhile" });
    case "handout_recorded_meanwhile": return t({ id: "offline423.handout_label", message: "Another handout was recorded meanwhile" });
    case "loan_state_changed": return t`The loan changed meanwhile`;
    case "evidence_missing": case "evidence_invalid": return t`Photo missing or unreadable`;
    case "command_expired": case "lease_expired": case "clock_skew": return t`Saved too long offline`;
    case "station_revoked": case "session_mismatch": case "permission_revoked": return t`Station or operator no longer allowed`;
    case "box_scan_required": case "box_mismatch": return t`Box not scanned or wrong box`;
    case "inventory_unavailable": return t`Not enough stock`;
    case "membership_required": case "waiver_required": case "presence_expired": case "deposit_unsettled":
    case "requester_blocked": case "overdue_block": case "eligibility_refused": case "minor_refused": case "lending_rules": return t`Borrower not eligible`;
    case "event_only_product": return t`Item can no longer be lent`;
    case "storage_unavailable": case "server_unavailable": case "rate_limited": return t`Could not reach the server`;
    case "predecessor_missing": case "predecessor_pending": case "predecessor_failed": return t`An earlier handover failed first`;
    default: return t`Not saved`;
  }
}

const closedGuidance = () => t`The space was closed for changes and this shift's offline time ran out first. Keep this evidence and record the handover online once the space is open.`;

/** Next step of a handover that waits because the space is closed (423). */
export const closedSpaceWaiting = () => t`The space is not accepting changes right now. This handover is kept on this device and sent by itself once the space accepts changes again. If this shift ends first, record it online.`;

// Failures the Station decides on its own, before the server sees the command (decision 2158). Kept apart from the
// server catalogue above, which mirrors the server's failure codes one to one.
const CLIENT_GUIDANCE = (): Record<string, string> => ({
  // Only reached when the shift's offline time ran out before the space opened again.
  space_read_only: closedGuidance(),
  space_suspended: closedGuidance(),
  tenant_migration_quiesced: closedGuidance(),
  not_found: t`The server no longer takes this handover from this Station. The space may have been archived or moved to another server. Keep this evidence and ask a Space Manager where to record it.`,
  storage_destination_refused: t`This Station refused the evidence storage address, so the photo was not sent. Keep this evidence and ask the platform team to check the storage settings.`,
});

export function replayGuidance(code: string | null) {
  return REPLAY_GUIDANCE[code ?? ""] ?? CLIENT_GUIDANCE()[code ?? ""]
    ?? t`Keep this evidence and ask authorized staff to review the handover.`;
}

/** Translated name of an offline handover operation (`ReplayEnvelope.kind`). */
export function kioskOperationLabel(kind: string): string {
  switch (kind) {
    case "assign_box": return t`Assign box`;
    case "reviewed_issue": return t`Issue request`;
    case "reviewed_return": return t`Return request`;
    case "direct_handout": return t`Direct handout`;
    case "direct_return": return t`Direct return`;
    default: return kind.replace(/_/g, " ");
  }
}

/** Translated wording for how a retained failure was resolved. */
export function replayResolutionLabel(code: string): string {
  return code === "acknowledged_no_change" ? t`Acknowledged, no change`
    : code === "replaced_online" ? t`Replaced online` : code.replace(/_/g, " ");
}

/** Translated wording for a locally queued command's status. */
export function kioskCommandStatusLabel(status: string): string {
  switch (status) {
    case "queued": return t`Queued`;
    case "preparing": return t`Preparing`;
    case "uploading": return t`Uploading`;
    case "executing": return t`Sending`;
    case "succeeded": return t`Confirmed`;
    case "failed": return t`Failed`;
    default: return status.replace(/_/g, " ");
  }
}
