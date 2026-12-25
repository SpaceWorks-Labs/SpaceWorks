import { t } from "@lingui/core/macro";
import { onSessionCleared, currentSessionContext } from "./api/sessionContext";
import { getSessionOwner } from "./api/sessionTokens";
import { decryptBytes, deleteScopes, encryptBytes, expired, keyFor, openEncryptedDatabase, readKey, requestValue, transactionDone, type Ciphertext } from "./encryptedIndexedDb";

/**
 * Text a person typed for one event and has not sent, kept encrypted on this device: a mentor's visit and a judge's
 * scores. A `scope` names the person, the event and the round, so nobody else is ever offered it. It goes when it is
 * sent, when the round closes, on sign-out, and when somebody else signs in here. A session that only ran out keeps it.
 */
const DB = "spaceworks-mentor-round-drafts-v1";
const PAUSE = 300;
type Row = { id: string; scope: string; closesAt: string; owner?: string; encrypted: Ciphertext };
type Kept = { scope: string; closesAt: string; owner: string; value: unknown; timer?: number; done?: (kept: boolean) => void };
/** What this tab holds: answers at once, and still works where the browser refuses storage. */
const kept = new Map<string, Kept>();
let generation = 0;
let queue: Promise<unknown> = Promise.resolve();

const key = (scope: string, id: number) => `${scope}:${id}`;
const owner = () => getSessionOwner(currentSessionContext());
async function database() { return openEncryptedDatabase(DB, 1, [{ name: "keys" }, { name: "drafts", keyPath: "id" }]); }
/** One after another, so a removal is never overtaken by a save that began before it. */
function inTurn<T>(work: (db: IDBDatabase) => Promise<T>): Promise<T> {
  const next = queue.then(async () => {
    const db = await database();
    try { return await work(db); } finally { db.close(); }
  });
  queue = next.catch(() => undefined);
  return next;
}
const rowsOf = (db: IDBDatabase) => requestValue<Row[]>(db.transaction("drafts").objectStore("drafts").getAll());
async function removeRow(db: IDBDatabase, id: string) {
  const tx = db.transaction("drafts", "readwrite");
  const done = transactionDone(tx);
  tx.objectStore("drafts").delete(id);
  await done;
}
function forget(matches: (row: Kept, id: string) => boolean) {
  for (const [id, row] of kept) if (matches(row, id)) { window.clearTimeout(row.timer); kept.delete(id); }
}

onSessionCleared((_context, end) => {
  if (end === "expired") return;
  if (end === "signed_in") {
    const mine = owner();
    forget(row => row.owner !== mine);
    if (typeof indexedDB === "undefined") return;
    void inTurn(async db => {
      const others = (await rowsOf(db)).filter(row => row.owner !== mine).map(row => row.scope);
      if (others.length) await deleteScopes(db, ["drafts"], others);
    }).catch(() => undefined);
    return;
  }
  generation += 1;
  forget(() => true);
  if (typeof indexedDB !== "undefined") indexedDB.deleteDatabase(DB);
});

export async function saveDeviceDraft(scope: string, id: number, closesAt: string, value: unknown, by = owner()) {
  if (expired(closesAt)) throw new Error(t`This round has closed. The draft cannot be saved.`);
  const bytes = new TextEncoder().encode(JSON.stringify(value));
  if (bytes.byteLength > 64_000) throw new Error(t`Keep this visit draft below 64 KB.`);
  const started = generation;
  await inTurn(async db => {
    if (generation !== started) return;
    const encrypted = await encryptBytes(await keyFor(db, scope), bytes.buffer, key(scope, id));
    // Signed out while this was being written: nothing may come back after that.
    if (generation !== started) return;
    const tx = db.transaction("drafts", "readwrite");
    const done = transactionDone(tx);
    tx.objectStore("drafts").put({ id: key(scope, id), scope, closesAt, owner: by, encrypted } satisfies Row);
    await done;
    await prune(db, scope);
  });
}
/** Rounds that have closed. `current` was just written with its present closing time. */
async function prune(db: IDBDatabase, current?: string) {
  const old = (await rowsOf(db)).filter(row => row.scope !== current && expired(row.closesAt)).map(row => row.scope);
  if (old.length) await deleteScopes(db, ["drafts"], old);
}
export const pruneDeviceDrafts = () => inTurn(db => prune(db));

/** `closesAt` is the round's present closing time, when known: it may have moved since the draft was kept. */
export async function readDeviceDraft<T = Record<string, unknown>>(scope: string, id: number, closesAt?: string): Promise<T | null> {
  return inTurn(async db => {
    const row = await requestValue<Row | undefined>(db.transaction("drafts").objectStore("drafts").get(key(scope, id)));
    if (!row) return null;
    if (expired(closesAt ?? row.closesAt)) { await deleteScopes(db, ["drafts"], [scope]); return null; }
    const secret = await readKey(db, scope);
    if (!secret) return null;
    return JSON.parse(new TextDecoder().decode(await decryptBytes(secret, row.encrypted, key(scope, id)))) as T;
  });
}
/** What this tab still holds, without waiting for the device. */
export function heldDraft<T>(scope: string, id: number): T | null {
  const row = kept.get(key(scope, id));
  return row && !expired(row.closesAt) ? row.value as T : null;
}
/** Holds what was typed at once and writes it to the device after a short pause; `done` says whether that worked. */
export function holdDraft(scope: string, id: number, closesAt: string, value: unknown, done?: (kept: boolean) => void) {
  const at = key(scope, id);
  window.clearTimeout(kept.get(at)?.timer);
  const row: Kept = { scope, closesAt, owner: owner(), value, done };
  row.timer = window.setTimeout(() => write(at, id, row), PAUSE);
  kept.set(at, row);
}
function write(at: string, id: number, row: Kept) {
  window.clearTimeout(row.timer); row.timer = undefined;
  void saveDeviceDraft(row.scope, id, row.closesAt, row.value, row.owner)
    .then(() => true, () => false).then(ok => { if (kept.get(at) === row) row.done?.(ok); });
}
// A phone that is locked or switches app may close the tab without another word.
if (typeof document !== "undefined") document.addEventListener("visibilitychange", () => {
  if (document.visibilityState !== "hidden") return;
  for (const [at, row] of kept) if (row.timer !== undefined) write(at, Number(at.slice(row.scope.length + 1)), row);
});

/** Removes one draft once it is sent; the others of the round stay. */
export async function clearDeviceDraft(scope: string, id: number) {
  forget((_row, at) => at === key(scope, id));
  await inTurn(db => removeRow(db, key(scope, id)));
}
export async function clearDeviceDrafts(scope: string) {
  forget(row => row.scope === scope);
  await inTurn(db => deleteScopes(db, ["drafts"], [scope]));
}
