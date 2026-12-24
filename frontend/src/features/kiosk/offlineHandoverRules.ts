import { t } from "@lingui/core/macro";
import type { KioskWorkPackage } from "./kioskApi";
import type { ReplayEnvelope } from "./kioskReplayApi";
import type { LocalCommand } from "./offlineQueueTypes";
import { labelsNeededFor } from "./kioskReturns";
import { toolLabelsReason } from "./KioskToolLabels";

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
  if (!work.box && !done("assign_box")) return t`Assign a box to this handover first.`;
  // Saved by an older version, which did not say which tools need their own label.
  if (work.lines.some(line => line.requires_asset_qr === undefined)) return t`Reconnect and load this handover again to see which tool labels it needs.`;
  return toolLabelsReason(labelsNeededFor(work), labels);
}
