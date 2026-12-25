import type { BadgeReceipt } from "./eventBadges/deskBadgeApi";
import type { OfflineRoster, QueuedCheckIn, SyncOutcome } from "./eventCheckInOfflineApi";
import { openEncryptedDatabase, requestValue, transactionDone, keyFor, encryptBytes, decryptBytes, expired as isExpired } from "../../lib/encryptedIndexedDb";

/**
 * How an event's offline check-in lies on the device (screens-01b-r3 F2). One event has two records: the attendee
 * list under `scope` (after a refusal only the guests of unsent check-ins), and what was never sent under
 * `unsent|scope`, which holds no name. So taking the names away is
 * always a delete and needs no storage. A record without `split` was written before that and holds both.
 */
const DB_NAME = "spaceworks-event-checkin-v1";
const DB_VERSION = 1;
const KEY_STORE = "keys";
const BLOB_STORE = "blobs";
const WORK = "unsent|";

/** A check-in or badge print that no sign-in can send any more: that guest has to be checked in again (decision 2341). */
export type LostCheckIn = { operation_id: string; checkin_token?: string; registration_id?: number; occurred_at: string };

export type OfflineCheckInState = {
  roster: OfflineRoster;
  operations: QueuedCheckIn[];
  /** Check-ins the server refused; kept until the person has noted them. */
  conflicts: SyncOutcome[];
  lastSyncedAt: string | null;
  /** Badge prints made offline, sent with the next sync (idempotent by operation_id). */
  badgeReceipts?: BadgeReceipt[];
  /** Left by an earlier PIN sign-in of this station; listed until staff tick each guest off. */
  lost?: LostCheckIn[];
  /**
   * The attendee list is gone (roster expired, signed out, or refused); only unsent work is left (decision 2271).
   * After a refusal `roster.registrations` still names the guests of that work, and nobody else.
   */
  namesRemoved?: true;
  /** The server's last refusal of this unsent work, kept so a reload still says why. */
  refusal?: string;
};

type StoredBlob = { scope: string; expiresAt: string; iv: ArrayBuffer; ciphertext: ArrayBuffer; split?: true };
export type Records = { names?: StoredBlob; work?: StoredBlob };

export function openDatabase() {
  return openEncryptedDatabase(DB_NAME, DB_VERSION, [{ name: KEY_STORE }, { name: BLOB_STORE, keyPath: "scope" }]);
}

/** Check-ins or badge prints that only exist on this device until they are synchronized. */
export function unsentCount(state: OfflineCheckInState | null) {
  return (state?.operations.length ?? 0) + (state?.badgeReceipts?.length ?? 0);
}
/** Something the person at the door still has to send, or to know about. */
export const hasLeftovers = (state: OfflineCheckInState | null) => unsentCount(state) > 0 || Boolean(state?.conflicts?.length || state?.lost?.length);

export const withoutNames = (state: OfflineCheckInState): OfflineCheckInState => ({
  ...state, namesRemoved: true, roster: { ...state.roster, registrations: [], badges: undefined },
});
export const onlyNames = (roster: OfflineRoster): OfflineCheckInState => ({ roster, operations: [], conflicts: [], lastSyncedAt: null });

/** The guests of what was not sent, without anybody else. */
function unsentGuests(state: OfflineCheckInState) {
  const codes = new Set([...state.operations, ...state.lost ?? []].map(item => item.checkin_token));
  const people = new Set([...state.badgeReceipts ?? [], ...state.lost ?? []].map(item => item.registration_id));
  return state.roster.registrations.filter(row => (row.checkin_token && codes.has(row.checkin_token)) || people.has(row.registration_id))
    .map(({ registration_id, checkin_token, name, host_waiver_state }) => ({ registration_id, checkin_token, name, host_waiver_state }));
}

/** The list record after a refusal: it goes at the server's deadline, and at once when the names must leave. */
export function onlyUnsentGuests(state: OfflineCheckInState): OfflineCheckInState | null {
  const registrations = unsentGuests(state);
  return registrations.length ? { namesRemoved: true, ...onlyNames({
    ...state.roster, registrations, badges: undefined, expires_at: state.roster.sync_deadline }) } : null;
}

export async function readRecords(db: IDBDatabase, scope: string): Promise<Records> {
  const store = db.transaction(BLOB_STORE).objectStore(BLOB_STORE);
  const [names, work] = await Promise.all([requestValue(store.get(scope)), requestValue(store.get(WORK + scope))]) as [StoredBlob?, StoredBlob?];
  return { names, work };
}

/** Every event on this device: `[scope, records]`. */
export async function allRecords(db: IDBDatabase): Promise<Array<[string, Records]>> {
  const blobs = await requestValue(db.transaction(BLOB_STORE).objectStore(BLOB_STORE).getAll()) as StoredBlob[];
  const found = new Map<string, Records>();
  for (const blob of blobs) {
    const work = blob.scope.startsWith(WORK);
    const scope = work ? blob.scope.slice(WORK.length) : blob.scope;
    found.set(scope, { ...found.get(scope), [work ? "work" : "names"]: blob });
  }
  return [...found];
}

/** Undefined when the key is gone, the record was altered, or its expiry disagrees with the pruning metadata. */
async function decode(db: IDBDatabase, blob?: StoredBlob): Promise<OfflineCheckInState | undefined> {
  if (!blob) return undefined;
  // Outside the `try`: a read that fails is an error to report, never "nothing here", which would delete the record.
  const key = await requestValue(db.transaction(KEY_STORE).objectStore(KEY_STORE).get(blob.scope)) as CryptoKey | undefined;
  if (!key) return undefined;
  try {
    const state = JSON.parse(new TextDecoder().decode(await decryptBytes(key, blob))) as OfflineCheckInState;
    return state.roster.expires_at === blob.expiresAt ? state : undefined;
  } catch { return undefined; }
}

/** The two records as one state: with the attendee list while it is valid, else only what is left to send or note. */
export async function assemble(db: IDBDatabase, records: Records): Promise<OfflineCheckInState | null> {
  const names = await decode(db, records.names);
  const work = await decode(db, records.work) ?? (names && !records.names?.split ? names : undefined);
  if (names && !names.namesRemoved && !isExpired(names.roster.expires_at)) {
    const { namesRemoved: _gone, ...rest } = work ?? names;
    return { ...rest, roster: names.roster };
  }
  if (!work || !hasLeftovers(work)) return null;
  const left = withoutNames(work);
  if (names?.namesRemoved && !isExpired(names.roster.expires_at)) left.roster.registrations = names.roster.registrations;
  return left;
}

const sameBlob = (left?: StoredBlob, right?: StoredBlob) =>
  !left || !right ? left === right : String(new Uint8Array(left.iv)) === String(new Uint8Array(right.iv));

/**
 * Write or delete (`null`) one or both records, only if nobody replaced what was read. Encryption cannot run inside
 * an IndexedDB transaction, so a second tab may write between our read and our write; every write has a fresh IV,
 * which makes the IV a version number. False means: read again and start over.
 */
export async function commit(db: IDBDatabase, scope: string, previous: Records,
  next: { names?: OfflineCheckInState | null; work?: OfflineCheckInState | null }, allowed: () => boolean = () => true) {
  const changes: Array<{ id: string; key?: CryptoKey; blob?: StoredBlob }> = [];
  for (const [id, state] of [[scope, next.names], [WORK + scope, next.work]] as const) {
    if (state === undefined) continue;
    if (state === null) { changes.push({ id }); continue; }
    const key = await keyFor(db, id);
    const encrypted = await encryptBytes(key, new TextEncoder().encode(JSON.stringify(state)).buffer);
    changes.push({ id, key, blob: { scope: id, expiresAt: state.roster.expires_at, split: true, ...encrypted } });
  }
  const transaction = db.transaction([KEY_STORE, BLOB_STORE], "readwrite");
  const done = transactionDone(transaction);
  const keys = transaction.objectStore(KEY_STORE), blobs = transaction.objectStore(BLOB_STORE);
  const names = blobs.get(scope) as IDBRequest<StoredBlob | undefined>;
  const work = blobs.get(WORK + scope) as IDBRequest<StoredBlob | undefined>;
  let written = false;
  work.onsuccess = () => {
    if (!sameBlob(names.result, previous.names) || !sameBlob(work.result, previous.work) || !allowed()) return;
    for (const { id, key, blob } of changes) {
      // The key goes in with its record: another tab may have deleted both since we read the key.
      if (key && blob) { keys.put(key, id); blobs.put(blob); } else { keys.delete(id); blobs.delete(id); }
    }
    written = true;
  };
  await done;
  return written;
}
