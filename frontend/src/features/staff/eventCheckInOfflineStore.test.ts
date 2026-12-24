// @vitest-environment node
import { beforeEach, afterEach, describe, expect, it, vi } from "vitest";
import { installMemoryIndexedDb } from "../../test/memoryIndexedDb";
import { openEncryptedDatabase, transactionDone, encryptBytes, requestValue } from "../../lib/encryptedIndexedDb";
import { UnsentCheckInsError, countUnsentOfOtherAccounts, refuseOfflineState, loadOfflineState, queueBadgeReceipt, queueOfflineCheckIn, applySyncResults, wipeOfflineScopes, pruneExpiredOfflineStates, saveOfflineRoster } from "./eventCheckInOfflineStore";
import type { OfflineRoster } from "./eventCheckInOfflineApi";

const roster: OfflineRoster = {
  lease_token: "legacy-lease", lease_id: "lease", server_time: "2026-10-10T00:00:00Z",
  issued_at: "2026-10-10T00:00:00Z", expires_at: "2999-01-01T00:00:00Z",
  scan_opens_at: "2026-10-10T00:00:00Z", scan_closes_at: "2999-01-01T00:00:00Z", sync_deadline: "2999-01-01T00:00:00Z",
  event: { id: 1, title: "Event", starts_at: "2026-10-10T00:00:00Z", ends_at: "2999-01-01T00:00:00Z" },
  registrations: [{ registration_id: 1, checkin_token: "private-qr", name: "Person", host_waiver_state: "on_file" }],
};
beforeEach(() => { installMemoryIndexedDb(); });
afterEach(() => { vi.unstubAllGlobals(); });

describe("event encrypted storage compatibility", () => {
  it("reads a pre-extraction version-one fixture encrypted without AAD", async () => {
    const db = await openEncryptedDatabase("spaceworks-event-checkin-v1", 1, [
      { name: "keys" }, { name: "blobs", keyPath: "scope" },
    ]);
    const scope = "staff:3:1";
    const key = await crypto.subtle.generateKey({ name: "AES-GCM", length: 256 }, false, ["encrypt", "decrypt"]);
    const state = { roster, operations: [], conflicts: [], lastSyncedAt: null };
    // Exact old blob wire format, generated independently of the shared adapter.
    const iv = crypto.getRandomValues(new Uint8Array(12));
    const ciphertext = await crypto.subtle.encrypt({ name: "AES-GCM", iv }, key, new TextEncoder().encode(JSON.stringify(state)));
    const tx = db.transaction(["keys", "blobs"], "readwrite");
    const done = transactionDone(tx);
    tx.objectStore("keys").put(key, scope);
    tx.objectStore("blobs").put({ scope, expiresAt: roster.expires_at, iv: iv.buffer, ciphertext });
    await done; db.close();
    expect(await loadOfflineState(scope)).toEqual(state);
    const op = { operation_id: "op", checkin_token: "private-qr", reported_occurred_at: "2026-10-10T01:00:00Z" };
    expect((await queueOfflineCheckIn(scope, op)).operations).toEqual([op]);
    const outcome = { operation_id: "op", outcome: "registration_changed" as const };
    const synced = await applySyncResults(scope, [outcome], "2026-10-10T02:00:00Z");
    expect(synced?.operations).toEqual([]);
    expect(synced?.conflicts).toEqual([outcome]);
    expect(synced?.lastSyncedAt).toBe("2026-10-10T02:00:00Z");
  });

  it("preserves prefix wipe and expiry cleanup of keys and blobs", async () => {
    await saveOfflineRoster("staff:3:1", roster);
    await saveOfflineRoster("staff:4:1", roster);
    await saveOfflineRoster("expired", { ...roster, expires_at: "2000-01-01T00:00:00Z" });
    await wipeOfflineScopes("staff:3:"); await pruneExpiredOfflineStates();
    expect(await loadOfflineState("staff:3:1")).toBeNull();
    expect(await loadOfflineState("expired")).toBeNull();
    expect(await loadOfflineState("staff:4:1")).not.toBeNull();
    const db = await openEncryptedDatabase("spaceworks-event-checkin-v1", 1, []);
    expect(await requestValue(db.transaction("keys").objectStore("keys").getAllKeys())).toEqual(["staff:4:1"]);
    db.close();
  });

  it("refuses state whose encrypted expiry disagrees with plaintext pruning metadata", async () => {
    const db = await openEncryptedDatabase("spaceworks-event-checkin-v1", 1, [{ name: "keys" }, { name: "blobs", keyPath: "scope" }]);
    const key = await crypto.subtle.generateKey({ name: "AES-GCM", length: 256 }, false, ["encrypt", "decrypt"]);
    const encrypted = await encryptBytes(key, new TextEncoder().encode(JSON.stringify({ roster })).buffer);
    const tx = db.transaction(["keys", "blobs"], "readwrite"); const done = transactionDone(tx);
    tx.objectStore("keys").put(key, "bad");
    tx.objectStore("blobs").put({ scope: "bad", expiresAt: "2998-01-01T00:00:00Z", ...encrypted });
    await done; db.close();
    expect(await loadOfflineState("bad")).toBeNull();
  });
});

describe("offline badge receipts", () => {
  it("queues a print receipt in the encrypted state and clears it once synced", async () => {
    await saveOfflineRoster("staff:9:1", roster);
    const receipt = { operation_id: "r1", registration_id: 1, method: "offline" as const, printed_at: "2026-10-10T01:00:00Z" };
    expect((await queueBadgeReceipt("staff:9:1", receipt)).badgeReceipts).toEqual([receipt]);
    expect((await loadOfflineState("staff:9:1"))?.badgeReceipts).toEqual([receipt]);
    const synced = await applySyncResults("staff:9:1", [], "2026-10-10T02:00:00Z", [receipt]);
    expect(synced?.badgeReceipts).toEqual([]);
  });
});

describe("unsent check-ins (screens-01b F2)", () => {
  const scope = "staff:3:7";
  const op = (id: string) => ({ operation_id: id, checkin_token: "private-qr", reported_occurred_at: "2026-10-10T01:00:00Z" });
  const newer = { ...roster, lease_token: "new-lease" };
  const ids = async () => (await loadOfflineState(scope))?.operations.map(item => item.operation_id).sort();

  it("a roster refresh keeps the queue and the lease it was recorded under, until it is sent", async () => {
    await saveOfflineRoster(scope, roster);
    await queueOfflineCheckIn(scope, op("a"));
    await expect(saveOfflineRoster(scope, newer)).rejects.toBeInstanceOf(UnsentCheckInsError);
    // Read again from storage, as a reloaded page does.
    expect(await loadOfflineState(scope)).toMatchObject({ roster: { lease_token: "legacy-lease" }, operations: [op("a")] });
    await applySyncResults(scope, [{ operation_id: "a", outcome: "applied" }], "2026-10-10T02:00:00Z");
    expect((await saveOfflineRoster(scope, newer)).roster.lease_token).toBe("new-lease");
  });

  it("unsent badge prints block a refresh too", async () => {
    await saveOfflineRoster(scope, roster);
    await queueBadgeReceipt(scope, { operation_id: "r", registration_id: 1, method: "offline", printed_at: "2026-10-10T01:00:00Z" });
    await expect(saveOfflineRoster(scope, newer)).rejects.toBeInstanceOf(UnsentCheckInsError);
  });

  it("two tabs queueing at the same moment both keep their check-in", async () => {
    await saveOfflineRoster(scope, roster);
    await Promise.all(["a", "b", "c", "d"].map(id => queueOfflineCheckIn(scope, op(id))));
    expect(await ids()).toEqual(["a", "b", "c", "d"]);
  });

  it("a sync or a refresh in one tab does not drop what a second tab queues meanwhile", async () => {
    await saveOfflineRoster(scope, roster);
    await queueOfflineCheckIn(scope, op("a"));
    await Promise.all([applySyncResults(scope, [{ operation_id: "a", outcome: "applied" }], "2026-10-10T02:00:00Z"), queueOfflineCheckIn(scope, op("b"))]);
    expect(await ids()).toEqual(["b"]);
    await applySyncResults(scope, [{ operation_id: "b", outcome: "applied" }], "2026-10-10T02:00:00Z");
    await Promise.allSettled([saveOfflineRoster(scope, newer), queueOfflineCheckIn(scope, op("c"))]);
    expect(await ids()).toEqual(["c"]);
  });
});

describe("unsent work outlives the roster and the session (screens-01b-r2 F1, decision 2271)", () => {
  const scope = "session:person:5%3Aone%3Aweb:staff:7";
  const op = { operation_id: "a", checkin_token: "private-qr", reported_occurred_at: "2026-10-10T01:00:00Z" };
  const at = (time: string) => vi.setSystemTime(new Date(time));
  const lease = { ...roster, expires_at: "2026-10-10T08:00:00Z", sync_deadline: "2026-10-11T00:00:00Z" };
  beforeEach(async () => {
    vi.useFakeTimers({ toFake: ["Date"] }); at("2026-10-10T01:00:00Z");
    await saveOfflineRoster(scope, lease);
    await queueOfflineCheckIn(scope, op);
  });
  afterEach(() => { vi.useRealTimers(); });

  it("keeps the check-in and drops every attendee name when the roster expires", async () => {
    at("2026-10-10T09:00:00Z");
    await pruneExpiredOfflineStates();
    const state = await loadOfflineState(scope);
    expect(state?.operations).toEqual([op]);
    expect(state?.roster.lease_token).toBe("legacy-lease");
    expect(JSON.stringify(state)).not.toContain("Person");
    await expect(saveOfflineRoster(scope, roster)).rejects.toBeInstanceOf(UnsentCheckInsError);
    await expect(queueOfflineCheckIn(scope, { ...op, operation_id: "b" })).rejects.toThrow("The offline roster expired.");
    await applySyncResults(scope, [{ operation_id: "a", outcome: "applied" }], "2026-10-10T09:01:00Z");
    expect(await loadOfflineState(scope)).toBeNull();
  });
  it("does not delete it at the server's deadline: the person removes it", async () => {
    at("2026-10-12T00:00:00Z");
    await pruneExpiredOfflineStates();
    expect((await loadOfflineState(scope))?.operations).toEqual([op]);
  });
  it("a refusal keeps the check-in with the reason", async () => {
    expect(await refuseOfflineState(scope, "Lease revoked")).toMatchObject({ operations: [op], refusal: "Lease revoked", roster: { registrations: [] } });
  });
  it("signing out removes the names, and the same person finds the check-in in the next session", async () => {
    await wipeOfflineScopes("session:person:");
    const other = "session:person:6%3Atwo%3Aweb:staff:7";
    expect(await loadOfflineState(other)).toBeNull();
    expect(await countUnsentOfOtherAccounts(other)).toBe(1);
    const next = "session:person:5%3Athree%3Aweb:staff:7";
    const state = await loadOfflineState(next);
    expect(state?.operations).toEqual([op]);
    expect(JSON.stringify(state)).not.toContain("Person");
    expect(await loadOfflineState("session:person:5%3Athree%3Aweb:staff:8")).toBeNull();
    expect(await countUnsentOfOtherAccounts(other)).toBe(1);
    expect(await loadOfflineState(scope)).toMatchObject({ operations: [op] });
  });
});
