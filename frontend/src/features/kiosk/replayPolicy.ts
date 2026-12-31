import { StructuredApiError } from "../../lib/api/errors";
import { PresignedDestinationError } from "../events/programme/uploadPolicy";
import type { LocalCommand } from "./offlineQueueTypes";

// Only a disabled or rotated Station credential (the stolen-tablet case) deletes the queue. Every other authority
// failure stops the queue and keeps it, photos included, until staff clear it on purpose (decision 2128,
// persona-fx-lending-r2 F1): a lease can read as expired on the server while the tablet's clock says it is not.
const WIPE = new Set(["station_revoked"]);
const AUTHORITY = new Set(["lease_expired", "session_mismatch", "permission_revoked"]);
// Borrower refusals fail only their own handover; it stays on the device for recovery.
const DOMAIN_403 = new Set(["presence_expired", "membership_required", "waiver_required", "requester_blocked",
  "overdue_block", "eligibility_refused", "minor_refused", "lending_rules", "guest_pass_required", "guest_pass_no_borrow", "guest_pass_on_site_only", "guest_pass_deposit_required"]);
// A module or feature turned off is kept pending by the server until it is back (decision 537), so it retries too
// (persona-fx-lending-r3 F5); the queue deadline still ends it and the evidence is kept afterwards.
// The server's 423 codes for a space that is closed for a while: read-only, paused, or frozen for a move or a backup.
// It answers 404 for a space that has moved away or is archived, so that one is never retried.
export const CLOSED_SPACE = new Set(["space_read_only", "space_suspended", "tenant_migration_quiesced"]);
const RETRY = new Set(["claim_in_progress", "predecessor_pending", "rate_limited", "storage_unavailable", "server_unavailable",
  "module_disabled", "feature_disabled", ...CLOSED_SPACE]);

export function classifyReplayError(error: unknown) {
  // An upload address outside the storage allow-list is a deployment fault, not a lost connection: retrying cannot
  // fix it, so the command stops and is shown as failed for staff review (decision 2158).
  if (error instanceof PresignedDestinationError) return { action: "fail" as const, code: "storage_destination_refused" };
  if (!(error instanceof StructuredApiError)) return { action: "retry" as const, code: "network_unavailable" };
  const code = error.code ?? "server_refused";
  if (WIPE.has(code)) return { action: "wipe" as const, code };
  if (AUTHORITY.has(code) || error.status === 401 || error.status === 410
      || (error.status === 403 && !DOMAIN_403.has(code))) return { action: "stop" as const, code };
  // An untyped 5xx (a proxy or gateway during a deploy) is transient, not a refusal of this handover.
  if (RETRY.has(code) || error.status === 429 || error.status === 503 || (error.status >= 500 && !error.code)) {
    return { action: "retry" as const, code };
  }
  return { action: "fail" as const, code };
}

export function retryDelay(attempt: number, random = Math.random) {
  return Math.round(Math.min(60_000, 1000 * 2 ** Math.min(attempt, 6)) * (0.75 + random() * 0.5));
}

export function runnableCommands(commands: LocalCommand[], now = Date.now()) {
  const streams = new Map<string, LocalCommand[]>();
  for (const command of commands) {
    const id = command.envelope.aggregate_id;
    streams.set(id, [...(streams.get(id) ?? []), command]);
  }
  return [...streams.values()].flatMap((stream) => {
    stream.sort((a, b) => a.envelope.sequence - b.envelope.sequence);
    const first = stream.find((cmd) => cmd.status !== "succeeded");
    // An older version marked a closed space as failed for good; such a handover is sent again.
    const failed = first?.status === "failed" && !CLOSED_SPACE.has(first.lastFailure ?? "");
    return first && !failed && first.nextRetryAt <= now ? [first] : [];
  });
}
