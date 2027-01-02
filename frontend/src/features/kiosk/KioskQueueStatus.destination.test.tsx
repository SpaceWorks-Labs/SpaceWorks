import { fireEvent, render, screen, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { KioskQueueStatus } from "./KioskQueueStatus";
import { draft, lease, replayResult, session, work } from "./offlineTestFixtures";
import type { ReplayEnvelope } from "./kioskReplayApi";
import type { OfflineQueue } from "./offlineQueueTypes";

// Decision 2158: a handover whose evidence upload address was refused stops retrying and is shown as needing staff
// attention, with guidance for that failure, while the station keeps working.
it("shows a refused upload address as failed work that needs staff review", () => {
  const envelope: ReplayEnvelope = { ...draft(), kind: "reviewed_issue", payload: { request_id: 7 },
    evidence: { evidence_type: "issue", content_type: "image/jpeg", size_bytes: 5 } };
  const queue: OfflineQueue = { version: 1, scope: "1/2/session-uuid/lease-uuid/3", token: "token", apiBase: "/api/v1", session, lease,
    works: [{ id: "work", aggregateId: envelope.aggregate_id, work }],
    commands: [{ envelope, workPackageId: "work", evidenceRecordId: "photo", status: "failed", attempts: 1, nextRetryAt: 0,
      lastFailure: "storage_destination_refused", result: { ...replayResult(envelope, "prepared"), replay_id: "" }, uploaded: false }] };
  const retry = vi.fn();
  render(<KioskQueueStatus queue={queue} retry={retry} acknowledge={vi.fn()} />);
  expect(screen.getByText("0 pending · 1 failed")).toHaveAttribute("role", "status");
  const row = screen.getByText("Handover 1").closest("tr")!;
  expect(within(row).getByText("Failed")).toBeInTheDocument();
  expect(within(row).getByText("This Station refused the evidence storage address, so the photo was not sent. "
    + "Keep this evidence and ask the platform team to check the storage settings.")).toBeInTheDocument();
  expect(screen.getByText("Failed work needs staff review. Other handovers can continue.")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Acknowledge completion and clear local work" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Retry queued work" }));
  expect(retry).toHaveBeenCalledTimes(1);
});
