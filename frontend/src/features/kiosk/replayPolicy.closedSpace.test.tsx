import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { StructuredApiError } from "../../lib/api/errors";
import { KioskQueueStatus } from "./KioskQueueStatus";
import type { LocalCommand, OfflineQueue } from "./offlineQueueTypes";
import { draft, lease, session, work } from "./offlineTestFixtures";
import { classifyReplayError, runnableCommands } from "./replayPolicy";
import { replayGuidance } from "./replayRecoveryGuidance";

const CODES = ["space_read_only", "space_suspended", "tenant_migration_quiesced"];
const command = (patch: Partial<LocalCommand>): LocalCommand => ({ envelope: draft(), workPackageId: "w", evidenceRecordId: null,
  status: "queued", attempts: 1, nextRetryAt: 0, lastFailure: null, result: null, uploaded: false, ...patch });
const queue = (commands: LocalCommand[], extra: Partial<OfflineQueue> = {}): OfflineQueue => ({ version: 1, scope: "s", token: "t",
  apiBase: "/api", session, lease, works: [{ id: "w", aggregateId: "a", work }], commands, ...extra });

afterEach(cleanup);

describe("a closed space (423)", () => {
  it.each(CODES)("%s is tried again later", code => {
    expect(classifyReplayError(new StructuredApiError(423, { code }))).toEqual({ action: "retry", code });
  });

  it("an unknown 423 and a concealed space (moved or archived) stay failed", () => {
    expect(classifyReplayError(new StructuredApiError(423, { code: "stage_file_retained" })).action).toBe("fail");
    expect(classifyReplayError(new StructuredApiError(404, { code: "not_found" })).action).toBe("fail");
    expect(runnableCommands([command({ status: "failed", lastFailure: "not_found" })])).toEqual([]);
    expect(replayGuidance("not_found")).toContain("archived or moved to another server");
  });

  it.each(CODES)("a handover an older version marked failed for %s is sent again, not before its wait ends", code => {
    const old = command({ status: "failed", lastFailure: code });
    expect(runnableCommands([old])).toEqual([old]);
    expect(runnableCommands([command({ status: "failed", lastFailure: code, nextRetryAt: 2000 })], 1000)).toEqual([]);
  });

  it.each(CODES)("says while waiting for %s that the handover is kept", code => {
    render(<KioskQueueStatus queue={queue([command({ lastFailure: code })])} retry={() => {}} acknowledge={() => {}} />);
    expect(screen.getAllByText(/kept on this device and sent by itself/).length).toBeGreaterThan(0);
  });

  it("does not promise sending once the shift's offline time is over", () => {
    render(<KioskQueueStatus queue={queue([command({ lastFailure: "space_read_only" })], { stoppedAt: "2026-01-01T00:00:00Z" })}
      retry={() => {}} acknowledge={() => {}} />);
    expect(screen.queryByText(/sent by itself/)).not.toBeInTheDocument();
  });
});
