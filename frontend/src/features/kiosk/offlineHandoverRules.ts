import { t } from "@lingui/core/macro";
import type { KioskWorkPackage } from "./kioskApi";
import type { ReplayEnvelope } from "./kioskReplayApi";
import type { LocalCommand } from "./offlineQueueTypes";
import { labelsNeededFor } from "./kioskReturns";
import { toolLabelsReason } from "./KioskToolLabels";

/** The server trims the box code and a return's remark and refuses them blank; `required` alone lets spaces through (screens-09-r3 F3). */
export function offlineBlankText(operation: ReplayEnvelope["kind"], box: string, remark: string) {
  const returning = operation.endsWith("return");
  if ((returning || operation === "assign_box") && !box.trim()) return t`Scan the box or return QR to continue.`;
  return returning && !remark.trim() ? t`Add a return remark to continue.` : undefined;
}

/** What stops this borrower, as the server said when the request was loaded; only a new load can change it (screens-09-r3 F4). */
function borrowerRefusal(reason: string) {
  if (reason === "deposit_due") return t`The deposit is not paid yet. Reconnect to check it again.`;
  if (reason === "overdue") return t`The borrower has an overdue loan, so nothing more can be handed out. Reconnect to check it again.`;
  if (reason === "guest_pass") return t`The borrower's guest pass does not allow this. Reconnect to check it again.`;
  if (reason === "not_checked_in") return t`The borrower is not checked in. After they check in, reconnect to check it again.`;
  if (reason === "waiver_missing") return t`The borrower has to accept the current waiver first: in the app, or on paper at the desk. Then reconnect to check it again.`;
  if (reason === "membership_required") return t`The borrower has no active membership here. Someone who manages members can add or reactivate it. Then reconnect to check it again.`;
  if (reason === "term_lapsed") return t`The borrower's membership term has ended. Someone who manages members can renew it. Then reconnect to check it again.`;
  if (reason === "item_archived") return t`An item on this request was archived. Reconnect to check it again.`;
  if (reason === "event_only") return t`An item on this request is lent only through an event. Reconnect to check it again.`;
  if (reason === "lending_rules") return t`The borrower doesn't meet the lending rules. Someone who manages members can check. Then reconnect to check it again.`;
  if (reason === "borrow_limit") return t`This would take the borrower over the loan limit. Reconnect to check it again.`;
  // Also for a restricted, paused or ineligible borrower and the rules for minors: people at the desk can read this
  // screen, so those are not named (screens-09-r4 F1).
  return t`This request can't be issued right now. Reconnect to check it again.`;
}

/** Why the server would refuse this handover when it syncs, told while the borrower is still at the desk (screens-09-r2 F4).
 *  `queued` are this handover's commands on the device: the server runs them first, in order. Same order of checks as
 *  `handover_workflow.py`: the request's state, then its box, then one label for each tracked tool. */
export function offlineRefusal(operation: ReplayEnvelope["kind"], work: KioskWorkPackage | undefined, queued: LocalCommand[], labels: number) {
  if (!work || !operation.startsWith("reviewed") && operation !== "assign_box") return undefined;
  const done = (kind: ReplayEnvelope["kind"]) => queued.some(item => item.status !== "failed" && item.envelope.kind === kind);
  const issued = work.status !== "accepted" || done("reviewed_issue");
  if (operation === "reviewed_return") return issued ? undefined : t`Issue these items first. Nothing on this handover is out yet.`;
  if (issued) return t`These items are already issued.`;
  if (operation === "assign_box") return undefined;
  if (work.issue_blocked_reason) return borrowerRefusal(work.issue_blocked_reason);
  if (!work.box && !done("assign_box")) return t`Assign a box to this handover first.`;
  // Saved by an older version, which did not say which tools need their own label.
  if (work.lines.some(line => line.requires_asset_qr === undefined)) return t`Reconnect and load this handover again to see which tool labels it needs.`;
  return toolLabelsReason(labelsNeededFor(work), labels);
}
