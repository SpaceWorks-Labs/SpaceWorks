// @vitest-environment node
import { beforeEach, afterEach, describe, expect, it, vi } from "vitest";
import { installMemoryIndexedDb } from "../../test/memoryIndexedDb";
import { openEncryptedDatabase, transactionDone, encryptBytes, requestValue } from "../../lib/encryptedIndexedDb";
import { UnsentCheckInsError, countUnsentOfOtherAccounts, noteConflicts, refuseOfflineState, removeOfflineNames, loadOfflineState, nextNamesDeadline, queueBadgeReceipt, queueOfflineCheckIn, applySyncResults, wipeOfflineScopes, pruneExpiredOfflineStates, saveOfflineRoster, startNewStationSignIn, tickOffLost, wipeOfflineState } from "./eventCheckInOfflineStore";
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
    expect(synced?.conflicts).toEqual([{ ...outcome, checkin_token: "private-qr", occurred_at: "2026-10-10T01:00:00Z" }]);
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
    expect((await saveOfflineRoster(scope, newer))?.roster.lease_token).toBe("new-lease");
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
  it("a refusal keeps the check-in with the reason, and only its own guest's name (decision 2341)", async () => {
    await applySyncResults(scope, [{ operation_id: "a", outcome: "applied" }], "2026-10-10T01:10:00Z");
    await saveOfflineRoster(scope, { ...lease, registrations: [...lease.registrations, { registration_id: 2, checkin_token: "other-qr", name: "Somebody Else", host_waiver_state: "on_file" }] });
    await queueOfflineCheckIn(scope, op);
    const guest = { registration_id: 1, name: "Person" };
    expect(await refuseOfflineState(scope, "Lease revoked")).toMatchObject({ operations: [op], refusal: "Lease revoked", roster: { registrations: [guest] } });
    const kept = await loadOfflineState(scope);
    expect(kept).toMatchObject({ namesRemoved: true, operations: [op], refusal: "Lease revoked", roster: { registrations: [guest] } });
    expect(JSON.stringify(kept)).not.toContain("Somebody Else");
    at("2026-10-11T00:00:01Z");
    await pruneExpiredOfflineStates();
    const late = await loadOfflineState(scope);
    expect(late?.operations).toEqual([op]);
    expect(JSON.stringify(late)).not.toContain("Person");
  });
  it.each([
    ["signed out", () => wipeOfflineScopes("session:person:")],
    ["switched off", () => removeOfflineNames(scope)],
  ])("a refused device that is %s keeps no name at all (decision 2271)", async (_how, leave) => {
    await refuseOfflineState(scope, "Lease revoked");
    await leave();
    const state = await loadOfflineState(scope);
    expect(state?.operations).toEqual([op]);
    expect(JSON.stringify(state)).not.toContain("Person");
  });
  it("the name goes with the last record that needs it", async () => {
    await refuseOfflineState(scope, "Lease revoked");
    await applySyncResults(scope, [{ operation_id: "a", outcome: "outside_window" }], "2026-10-10T02:00:00Z");
    const state = await loadOfflineState(scope);
    expect(state?.conflicts).toHaveLength(1);
    expect(JSON.stringify(state)).not.toContain("Person");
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

describe("the guests to check in again keep their names (journeys-leads-2-r4 F1)", () => {
  const scope = "station:door";
  const at = (time: string) => vi.setSystemTime(new Date(time));
  const person = (registration_id: number, name: string) => ({ registration_id, name, checkin_token: `CODE-${registration_id}`, host_waiver_state: "on_file" as const });
  const lease = { ...roster, expires_at: "2026-10-10T08:00:00Z", sync_deadline: "2026-10-11T00:00:00Z",
    registrations: [person(1, "Asha Rao"), person(2, "Bo Lee"), person(3, "Cleo Unrelated")] };
  const op = (id: string, checkin_token: string) => ({ operation_id: id, checkin_token, reported_occurred_at: "2026-10-10T01:00:00Z" });
  const text = async () => JSON.stringify(await loadOfflineState(scope));
  const keys = async () => {
    const db = await openEncryptedDatabase("spaceworks-event-checkin-v1", 1, []);
    try { return await requestValue(db.transaction("blobs").objectStore("blobs").getAllKeys()); } finally { db.close(); }
  };
  beforeEach(async () => {
    vi.useFakeTimers({ toFake: ["Date"] }); at("2026-10-10T01:00:00Z");
    await saveOfflineRoster(scope, lease);
    await queueOfflineCheckIn(scope, op("a", "CODE-1"));
    await queueOfflineCheckIn(scope, op("b", "CODE-2"));
    await startNewStationSignIn(scope);
    // The next list holds only who is not checked in yet.
    await saveOfflineRoster(scope, { ...lease, lease_token: "new", registrations: [person(3, "Cleo Unrelated")] });
  });
  afterEach(() => { vi.useRealTimers(); });

  it("beside a list without them, after another download, sign-in and refusal, and after the list expired", async () => {
    const lostGuests = [{ name: "Asha Rao" }, { name: "Bo Lee" }];
    expect(await loadOfflineState(scope)).toMatchObject({ lostGuests, roster: { registrations: [{ name: "Cleo Unrelated" }] } });
    expect(await saveOfflineRoster(scope, { ...lease, registrations: [] })).toMatchObject({ lostGuests, roster: { registrations: [] } });
    await saveOfflineRoster(scope, { ...lease, registrations: [person(3, "Cleo Unrelated")] });
    at("2026-10-10T09:00:00Z");
    await pruneExpiredOfflineStates();
    expect(await loadOfflineState(scope)).toMatchObject({ lostGuests, namesRemoved: true });
    expect(await text()).not.toContain("Cleo Unrelated");
    await startNewStationSignIn(scope);
    expect(await refuseOfflineState(scope, "Refused")).toMatchObject({ lostGuests });
    expect(await loadOfflineState(scope)).toMatchObject({ lostGuests });
    at("2026-10-11T00:00:01Z");
    await pruneExpiredOfflineStates();
    expect((await loadOfflineState(scope))?.lost).toHaveLength(2);
    expect(await text()).not.toMatch(/Asha|Bo Lee/);
    expect(await keys()).toEqual([`unsent|${scope}`]);
  });
  it("until each is ticked off, and a scan of a named guest's code finds nobody on the list", async () => {
    await tickOffLost(scope, "a");
    expect(await text()).not.toContain("Asha Rao");
    expect(await text()).toContain("Bo Lee");
    expect((await loadOfflineState(scope))?.roster.registrations.map(row => row.name)).toEqual(["Cleo Unrelated"]);
    await tickOffLost(scope, "b");
    expect(await text()).not.toContain("Bo Lee");
    // The record with their names is gone; the list and the work record, which names nobody, stay.
    expect((await keys()).sort()).toEqual([scope, `unsent|${scope}`]);
  });
  it.each([
    ["signed out", () => wipeOfflineScopes("station:")],
    ["switched off", () => removeOfflineNames(scope)],
  ])("not on a device that is %s, by a plain delete", async (_how, leave) => {
    await leave();
    expect(await keys()).toEqual([`unsent|${scope}`]);
    expect((await loadOfflineState(scope))?.lost).toHaveLength(2);
    expect(await text()).not.toMatch(/Asha|Bo Lee|Cleo/);
  });
  it("not after everything was discarded", async () => {
    await wipeOfflineState(scope);
    expect(await keys()).toEqual([]);
  });
});

describe("a refused check-in says whose it was and when (P1 F7)", () => {
  const scope = "station:door";
  const at = (time: string) => vi.setSystemTime(new Date(time));
  const person = (registration_id: number, name: string) => ({ registration_id, name, checkin_token: `CODE-${registration_id}`, host_waiver_state: "on_file" as const });
  const lease = { ...roster, expires_at: "2026-10-10T08:00:00Z", sync_deadline: "2026-10-11T00:00:00Z",
    registrations: [person(1, "Asha Rao"), person(2, "Bo Lee"), person(3, "Cleo Unrelated")] };
  const refused = [
    { operation_id: "a", outcome: "lending_rules" as const, checkin_token: "CODE-1", occurred_at: "2026-10-10T01:01:00Z" },
    { operation_id: "b", outcome: "registration_changed" as const, checkin_token: "CODE-2", occurred_at: "2026-10-10T01:02:00Z" }];
  const answers = refused.map(({ operation_id, outcome }) => ({ operation_id, outcome }));
  const text = async () => JSON.stringify(await loadOfflineState(scope));
  beforeEach(async () => {
    vi.useFakeTimers({ toFake: ["Date"] }); at("2026-10-10T01:00:00Z");
    await saveOfflineRoster(scope, lease);
    for (const { operation_id, checkin_token, occurred_at } of refused) await queueOfflineCheckIn(scope, { operation_id, checkin_token, reported_occurred_at: occurred_at });
    // As the screen does it: the second batch brings the results of the first again.
    await applySyncResults(scope, answers.slice(0, 1), "2026-10-10T02:00:00Z");
    await applySyncResults(scope, answers, "2026-10-10T02:00:00Z");
  });
  afterEach(() => { vi.useRealTimers(); });

  it("after a reload, beside a list without them, and after the list expired, until the server's deadline", async () => {
    const named = { conflicts: refused, lostGuests: [{ name: "Asha Rao" }, { name: "Bo Lee" }] };
    expect(await loadOfflineState(scope)).toMatchObject(named);
    await saveOfflineRoster(scope, { ...lease, registrations: [person(3, "Cleo Unrelated")] });
    expect(await loadOfflineState(scope)).toMatchObject(named);
    at("2026-10-10T09:00:00Z");
    await pruneExpiredOfflineStates();
    expect(await loadOfflineState(scope)).toMatchObject({ ...named, namesRemoved: true });
    expect(await text()).not.toContain("Cleo Unrelated");
    at("2026-10-11T00:00:01Z");
    await pruneExpiredOfflineStates();
    expect((await loadOfflineState(scope))?.conflicts).toEqual(refused);
    expect(await text()).not.toMatch(/Asha|Bo Lee/);
  });
  it.each([
    ["noted", () => noteConflicts(scope, refused)],
    ["signed out", () => wipeOfflineScopes("station:")],
    ["switched off", () => removeOfflineNames(scope)],
  ])("and the names go once it is %s", async (_how, leave) => {
    await saveOfflineRoster(scope, { ...lease, registrations: [] });
    await leave();
    expect(await text()).not.toMatch(/Asha|Bo Lee/);
  });

  const newer = { ...lease, expires_at: "2026-10-12T08:00:00Z", sync_deadline: "2026-10-13T00:00:00Z", registrations: [person(3, "Cleo Unrelated")] };
  /** The guests in the stored name record itself, read past what the store shows. */
  async function storedNames() {
    const db = await openEncryptedDatabase("spaceworks-event-checkin-v1", 1, [{ name: "keys" }, { name: "blobs", keyPath: "scope" }]);
    const id = `again|${scope}`;
    const blob = await requestValue(db.transaction("blobs").objectStore("blobs").get(id)) as { iv: ArrayBuffer; ciphertext: ArrayBuffer } | undefined;
    const key = await requestValue(db.transaction("keys").objectStore("keys").get(id)) as CryptoKey | undefined;
    db.close();
    if (!blob || !key) return [];
    const state = JSON.parse(new TextDecoder().decode(await crypto.subtle.decrypt({ name: "AES-GCM", iv: new Uint8Array(blob.iv) }, key, blob.ciphertext))) as { roster: OfflineRoster };
    return state.roster.registrations.map(row => row.name);
  }
  it("a newer list with a later deadline does not keep the name longer (P1 F12)", async () => {
    await saveOfflineRoster(scope, newer);
    await saveOfflineRoster(scope, { ...newer, sync_deadline: "2026-10-14T00:00:00Z" });
    at("2026-10-10T23:59:00Z");
    await pruneExpiredOfflineStates();
    expect(await storedNames()).toEqual(["Asha Rao", "Bo Lee"]);
    expect(nextNamesDeadline((await loadOfflineState(scope))!)).toBe("2026-10-11T00:00:00Z");
    at("2026-10-11T00:00:01Z");
    expect((await loadOfflineState(scope))?.lostGuests).toBeUndefined();
    await pruneExpiredOfflineStates();
    expect(await storedNames()).toEqual([]);
    const state = await loadOfflineState(scope);
    expect(state?.conflicts).toMatchObject(refused);
    expect(state?.roster.registrations.map(row => row.name)).toEqual(["Cleo Unrelated"]);
    expect(nextNamesDeadline(state!)).toBe("2026-10-12T08:00:00Z");
  });
  it("and leaves a record it shares with a guest to check in again, who stays (P1 F12)", async () => {
    await saveOfflineRoster(scope, newer);
    await queueOfflineCheckIn(scope, { operation_id: "c", checkin_token: "CODE-3", reported_occurred_at: "2026-10-10T03:00:00Z" });
    await startNewStationSignIn(scope);
    expect(await storedNames()).toEqual(expect.arrayContaining(["Asha Rao", "Bo Lee", "Cleo Unrelated"]));
    at("2026-10-11T00:00:01Z");
    await pruneExpiredOfflineStates();
    expect(await storedNames()).toEqual(["Cleo Unrelated"]);
    expect((await loadOfflineState(scope))?.lostGuests?.map(row => row.name)).toEqual(["Cleo Unrelated"]);
  });
  it("and the name goes also when another tab writes during the clean-up (P1 F14)", async () => {
    await saveOfflineRoster(scope, newer);
    await queueOfflineCheckIn(scope, { operation_id: "c", checkin_token: "CODE-3", reported_occurred_at: "2026-10-10T03:00:00Z" });
    await startNewStationSignIn(scope);
    await saveOfflineRoster(scope, { ...newer, registrations: [person(4, "Dana New")] });
    at("2026-10-11T00:00:01Z");
    const encrypt = crypto.subtle.encrypt.bind(crypto.subtle);
    const spy = vi.spyOn(crypto.subtle, "encrypt").mockImplementationOnce(async (...args) => {
      await queueOfflineCheckIn(scope, { operation_id: "d", checkin_token: "CODE-4", reported_occurred_at: "2026-10-11T00:00:01Z" });
      return encrypt(...args);
    });
    try { await pruneExpiredOfflineStates(); } finally { spy.mockRestore(); }
    expect(await storedNames()).toEqual(["Cleo Unrelated"]);
    expect((await loadOfflineState(scope))?.operations.map(item => item.operation_id)).toContain("d");
  });
});

describe("names always leave, unsent work never does (screens-01b-r3)", () => {
  const session = (id: string, event = 7) => `session:person:5%3A${id}%3Aweb:staff:${event}`;
  const op = (id: string) => ({ operation_id: id, checkin_token: "private-qr", reported_occurred_at: "2026-10-10T01:00:00Z" });
  const ids = async (scope: string) => ((await loadOfflineState(scope))?.operations ?? []).map(item => item.operation_id);
  const open = () => openEncryptedDatabase("spaceworks-event-checkin-v1", 1, [{ name: "keys" }, { name: "blobs", keyPath: "scope" }]);
  /** Every stored record as text, read past the store. */
  async function everything() {
    const db = await open();
    const blobs = await requestValue(db.transaction("blobs").objectStore("blobs").getAll()) as Array<{ scope: string; iv: ArrayBuffer; ciphertext: ArrayBuffer }>;
    const texts = await Promise.all(blobs.map(async blob => {
      const key = await requestValue(db.transaction("keys").objectStore("keys").get(blob.scope)) as CryptoKey;
      return new TextDecoder().decode(await crypto.subtle.decrypt({ name: "AES-GCM", iv: new Uint8Array(blob.iv) }, key, blob.ciphertext));
    }));
    db.close();
    return texts;
  }
  /** From now on every write fails, as on a device without room; deletes still work. */
  function fillStorage() {
    const real = indexedDB;
    vi.stubGlobal("indexedDB", { open(name: string, version: number) {
      const request = real.open(name, version);
      let opened: (() => void) | undefined;
      Object.defineProperty(request, "onsuccess", { get: () => () => {
        const db = request.result, begin = db.transaction.bind(db);
        db.transaction = ((...args: Parameters<typeof begin>) => {
          const transaction = begin(...args), pick = transaction.objectStore.bind(transaction);
          transaction.objectStore = (store: string) => ({ ...pick(store), put() { throw new DOMException("full", "QuotaExceededError"); } }) as unknown as IDBObjectStore;
          return transaction;
        }) as typeof db.transaction;
        opened?.();
      }, set: (value: () => void) => { opened = value; } });
      return request;
    } });
    return () => { vi.stubGlobal("indexedDB", real); };
  }

  it("signing out with full storage removes the names of every event and keeps both queues (F2)", async () => {
    for (const event of [7, 8]) {
      await saveOfflineRoster(session("one", event), roster);
      await queueOfflineCheckIn(session("one", event), op(`op-${event}`));
    }
    const restore = fillStorage();
    await wipeOfflineScopes("session:person:");
    restore();
    const left = await everything();
    expect(left.join()).not.toContain("Person");
    expect(await ids(session("one", 7))).toEqual(["op-7"]);
    expect(await ids(session("one", 8))).toEqual(["op-8"]);
  });

  /** One record with names and queue, as the version before wrote it. */
  async function storeOneRecord(scope: string) {
    const db = await open();
    const key = await crypto.subtle.generateKey({ name: "AES-GCM", length: 256 }, false, ["encrypt", "decrypt"]);
    const state = { roster, operations: [op("old")], conflicts: [], lastSyncedAt: null };
    const encrypted = await encryptBytes(key, new TextEncoder().encode(JSON.stringify(state)).buffer);
    const tx = db.transaction(["keys", "blobs"], "readwrite"), done = transactionDone(tx);
    tx.objectStore("keys").put(key, scope);
    tx.objectStore("blobs").put({ scope, expiresAt: roster.expires_at, ...encrypted });
    await done; db.close();
  }
  it("a record from the version before loses its names and keeps its queue; one that cannot does not stop the next (F2)", async () => {
    await storeOneRecord(session("one", 7));
    await saveOfflineRoster(session("one", 8), roster);
    const restore = fillStorage();
    await expect(wipeOfflineScopes("session:person:")).rejects.toThrow();
    restore();
    expect(await loadOfflineState(session("one", 8))).toBeNull();
    await wipeOfflineScopes("session:person:");
    expect((await everything()).join()).not.toContain("Person");
    expect(await ids(session("one", 7))).toEqual(["old"]);
  });
  it("names that cannot be removed do not hide the unsent check-in beside them (screens-01b-r4 F1)", async () => {
    vi.useFakeTimers({ toFake: ["Date"], now: new Date("2999-01-02T00:00:00Z") });
    try {
      await storeOneRecord(session("one"));
      fillStorage();
      await expect(pruneExpiredOfflineStates()).rejects.toThrow();
      const state = await loadOfflineState(session("one"));
      expect(state?.operations).toEqual([op("old")]);
      expect(JSON.stringify(state)).not.toContain("Person");
    } finally { vi.useRealTimers(); }
  });
  it("the app start splits a record from the version before, so a later sign-out needs no room (F2)", async () => {
    await storeOneRecord(session("one"));
    await pruneExpiredOfflineStates();
    expect(await loadOfflineState(session("one"))).toMatchObject({ operations: [op("old")], roster: { registrations: [{ name: "Person" }] } });
    fillStorage();
    await wipeOfflineScopes("session:person:");
    expect((await everything()).join()).not.toContain("Person");
  });

  // A second tab may write at any moment between a read and the delete that follows it, so each moment is tried.
  const moments = Array.from({ length: 24 }, (_, ticks) => ticks);
  const wait = async (ticks: number) => { for (let tick = 0; tick < ticks; tick += 1) await new Promise(resolve => { setTimeout(resolve, 0); }); };
  /** The stored steps wait for timers, 15 ms each on Windows; hundreds of them need the immediate queue. */
  const fastTicks = () => { vi.stubGlobal("setTimeout", (run: () => void) => setImmediate(run)); vi.stubGlobal("clearTimeout", clearImmediate); };
  it("a check-in queued while the names are removed is still there, whenever it lands (F3)", async () => {
    fastTicks();
    for (const ticks of moments) {
      const scope = session("one", 100 + ticks);
      await saveOfflineRoster(scope, roster);
      const removal = wipeOfflineScopes(scope);
      await wait(ticks);
      const queued = await queueOfflineCheckIn(scope, op("b")).then(() => true, () => false);
      await removal;
      expect(await ids(scope), `after ${ticks} ticks`).toEqual(queued ? ["b"] : []);
    }
  });
  it("a check-in queued between reading an event and removing it is still there (F3)", async () => {
    const scope = session("one");
    await saveOfflineRoster(scope, roster);
    const decrypt = crypto.subtle.decrypt.bind(crypto.subtle);
    let release!: () => void;
    const held = new Promise<void>(resolve => { release = resolve; });
    const spy = vi.spyOn(crypto.subtle, "decrypt").mockImplementationOnce(async (...args) => { await held; return decrypt(...args); });
    try {
      const removal = wipeOfflineScopes(scope);
      await wait(20);
      // Removing names no longer reads them at all; then nothing is held and the check-in is refused, not lost.
      spy.mockRestore();
      const queued = await queueOfflineCheckIn(scope, op("b")).then(() => true, () => false);
      release();
      await removal;
      expect(await ids(scope)).toEqual(queued ? ["b"] : []);
    } finally { spy.mockRestore(); }
  });
  it("a check-in queued while a new session takes the queue over is still there, whenever it lands (F3)", async () => {
    fastTicks();
    for (const ticks of moments) {
      const old = session("one", 200 + ticks), next = session("two", 200 + ticks);
      await saveOfflineRoster(old, roster);
      await queueOfflineCheckIn(old, op("a"));
      const takeover = loadOfflineState(next);
      await wait(ticks);
      const queued = await queueOfflineCheckIn(old, op("b")).then(() => true, () => false);
      await takeover;
      const found = new Set([...await ids(next), ...await ids(old)]);
      expect([...found].sort(), `after ${ticks} ticks`).toEqual(queued ? ["a", "b"] : ["a"]);
    }
  });

  it("a refused check-in is kept without names until it is noted (F4)", async () => {
    vi.useFakeTimers({ toFake: ["Date"], now: new Date("2026-10-10T01:00:00Z") });
    try {
      const scope = session("one");
      const refused = { operation_id: "a", outcome: "registration_changed" as const };
      await saveOfflineRoster(scope, { ...roster, expires_at: "2026-10-10T08:00:00Z" });
      await queueOfflineCheckIn(scope, op("a"));
      vi.setSystemTime(new Date("2026-10-10T09:00:00Z"));
      await applySyncResults(scope, [refused], "2026-10-10T09:00:00Z");
      const kept = [{ ...refused, checkin_token: op("a").checkin_token, occurred_at: op("a").reported_occurred_at }];
      expect((await loadOfflineState(scope))?.conflicts).toEqual(kept);
      expect((await loadOfflineState(scope))?.conflicts).toEqual(kept);
      expect((await everything()).join()).not.toContain("Person");
      await noteConflicts(scope, [refused]);
      expect(await loadOfflineState(scope)).toBeNull();
      expect(await everything()).toEqual([]);
    } finally { vi.useRealTimers(); }
  });

  it("switching offline check-in off removes the names and keeps what is unsent (F5)", async () => {
    await saveOfflineRoster(session("one", 7), roster);
    await queueOfflineCheckIn(session("one", 7), op("a"));
    await saveOfflineRoster(session("one", 8), roster);
    await removeOfflineNames(session("one", 7));
    await removeOfflineNames(session("one", 8));
    expect((await everything()).join()).not.toContain("Person");
    expect(await ids(session("one", 7))).toEqual(["a"]);
    expect(await loadOfflineState(session("one", 8))).toBeNull();
  });

  it("stores nothing for a session that ended while the roster was on its way (F8)", async () => {
    let live = true;
    const saving = saveOfflineRoster(session("one"), roster, () => live);
    live = false;
    expect(await saving).toBeNull();
    expect(await everything()).toEqual([]);
  });
});
