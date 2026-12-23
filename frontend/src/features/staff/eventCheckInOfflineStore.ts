import { i18n } from "../../lib/i18n";
import type { BadgeReceipt } from "./eventBadges/deskBadgeApi";
import type { OfflineRoster, QueuedCheckIn, SyncOutcome } from "./eventCheckInOfflineApi";
import { openEncryptedDatabase, requestValue, transactionDone, keyFor, encryptBytes, decryptBytes, expired as isExpired, deleteScopes } from "../../lib/encryptedIndexedDb";

const DB_NAME = "spaceworks-event-checkin-v1";
const DB_VERSION = 1;
const KEY_STORE = "keys";
const BLOB_STORE = "blobs";

type StoredBlob = {
  scope: string;
  expiresAt: string;
  iv: ArrayBuffer;
  ciphertext: ArrayBuffer;
};

export type OfflineCheckInState = {
  roster: OfflineRoster;
  operations: QueuedCheckIn[];
  conflicts: SyncOutcome[];
  lastSyncedAt: string | null;
  /** Badge prints made offline, sent with the next sync (idempotent by operation_id). */
  badgeReceipts?: BadgeReceipt[];
};

function openDatabase() {
  return openEncryptedDatabase(DB_NAME, DB_VERSION, [
    { name: KEY_STORE }, { name: BLOB_STORE, keyPath: "scope" },
  ]);
}

/** Check-ins or badge prints that only exist on this device until they are synchronized. */
export function unsentCount(state: OfflineCheckInState | null) {
  return (state?.operations.length ?? 0) + (state?.badgeReceipts?.length ?? 0);
}

/** A new roster was refused because this device still holds work recorded under the old one. */
export class UnsentCheckInsError extends Error {
  constructor(readonly state: OfflineCheckInState) {
    super(i18n._({ id: "offline.unsent_first", message: "Synchronize first. Check-ins saved on this device have not been sent yet." }));
  }
}

function blobIn(db: IDBDatabase, scope: string) {
  return requestValue(db.transaction(BLOB_STORE).objectStore(BLOB_STORE).get(scope)) as Promise<StoredBlob | undefined>;
}

/** Undefined when the key is gone or the encrypted expiry disagrees with the pruning metadata. */
async function decode(db: IDBDatabase, scope: string, blob: StoredBlob): Promise<OfflineCheckInState | undefined> {
  const key = await requestValue(db.transaction(KEY_STORE).objectStore(KEY_STORE).get(scope)) as CryptoKey | undefined;
  if (!key) return undefined;
  const state = JSON.parse(new TextDecoder().decode(await decryptBytes(key, blob))) as OfflineCheckInState;
  return state.roster.expires_at === blob.expiresAt ? state : undefined;
}

const sameBlob = (left?: StoredBlob, right?: StoredBlob) =>
  !left || !right ? left === right : String(new Uint8Array(left.iv)) === String(new Uint8Array(right.iv));

/**
 * Store `state` only if nobody replaced the blob it was made from. Encryption cannot run inside an IndexedDB
 * transaction, so a second tab may write between our read and our write; every write has a fresh IV, which
 * makes the IV a version number.
 */
async function replace(db: IDBDatabase, scope: string, state: OfflineCheckInState, previous?: StoredBlob) {
  const key = await keyFor(db, scope);
  const encrypted = await encryptBytes(key, new TextEncoder().encode(JSON.stringify(state)).buffer);
  const transaction = db.transaction(BLOB_STORE, "readwrite");
  const done = transactionDone(transaction);
  const store = transaction.objectStore(BLOB_STORE);
  const request = store.get(scope) as IDBRequest<StoredBlob | undefined>;
  let written = false;
  request.onsuccess = () => {
    if (!sameBlob(request.result, previous)) return;
    store.put({ scope, expiresAt: state.roster.expires_at, ...encrypted } satisfies StoredBlob);
    written = true;
  };
  await done;
  return written;
}

/** Read, change and write back as one step, repeated when another tab wrote in between. Null when nothing is stored. */
async function update(scope: string, change: (state: OfflineCheckInState) => void): Promise<OfflineCheckInState | null> {
  const db = await openDatabase();
  try {
    for (;;) {
      const blob = await blobIn(db, scope);
      const state = blob && !isExpired(blob.expiresAt) ? await decode(db, scope, blob) : undefined;
      if (!state) return null;
      change(state);
      if (await replace(db, scope, state, blob)) return state;
    }
  } finally { db.close(); }
}

/**
 * Store a downloaded roster. Queued check-ins are only valid with the lease they were recorded under (the
 * server refuses a time before the lease was issued), so while any are unsent the old roster and its queue
 * stay and `UnsentCheckInsError` is thrown (screens-01b F2).
 */
export async function saveOfflineRoster(scope: string, roster: OfflineRoster) {
  const next: OfflineCheckInState = { roster, operations: [], conflicts: [], lastSyncedAt: null };
  const db = await openDatabase();
  try {
    for (;;) {
      const blob = await blobIn(db, scope);
      const stored = blob && !isExpired(blob.expiresAt) ? await decode(db, scope, blob) : undefined;
      if (stored && unsentCount(stored)) throw new UnsentCheckInsError(stored);
      if (await replace(db, scope, next, blob)) return next;
    }
  } finally { db.close(); }
}

export async function loadOfflineState(scope: string): Promise<OfflineCheckInState | null> {
  const db = await openDatabase();
  try {
    const blob = await blobIn(db, scope);
    if (!blob) return null;
    if (!isExpired(blob.expiresAt)) {
      const key = await requestValue(db.transaction(KEY_STORE).objectStore(KEY_STORE).get(scope));
      if (!key) return null;
      const state = await decode(db, scope, blob);
      if (state) return state;
    }
  } finally { db.close(); }
  await wipeOfflineState(scope);
  return null;
}

const rosterExpired = () => new Error(i18n._({ id: "offline.dc24a771fe3d", message: "The offline roster expired. Download it again." }));

export async function queueOfflineCheckIn(scope: string, operation: QueuedCheckIn) {
  const state = await update(scope, current => { current.operations.push(operation); });
  if (!state) throw rosterExpired();
  return state;
}

export async function queueBadgeReceipt(scope: string, receipt: BadgeReceipt) {
  const state = await update(scope, current => { current.badgeReceipts = [...(current.badgeReceipts ?? []), receipt]; });
  if (!state) throw rosterExpired();
  return state;
}

export async function applySyncResults(scope: string, outcomes: SyncOutcome[], recordedAt: string, sentReceipts: BadgeReceipt[] = []) {
  const completed = new Set(outcomes.map((item) => item.operation_id));
  const sent = new Set(sentReceipts.map((item) => item.operation_id));
  return update(scope, state => {
    state.operations = state.operations.filter((item) => !completed.has(item.operation_id));
    state.badgeReceipts = (state.badgeReceipts ?? []).filter((item) => !sent.has(item.operation_id));
    state.conflicts = outcomes.filter((item) => !["applied", "duplicate_operation"].includes(item.outcome));
    state.lastSyncedAt = recordedAt;
  });
}

export async function wipeOfflineState(scope: string) {
  const db = await openDatabase();
  try {
    await deleteScopes(db, [BLOB_STORE], [scope]);
  } finally { db.close(); }
}

export async function wipeOfflineScopes(prefix: string) {
  const db = await openDatabase();
  try {
    const blobs = await requestValue(
      db.transaction(BLOB_STORE).objectStore(BLOB_STORE).getAll(),
    ) as StoredBlob[];
    const matching = blobs.filter((blob) => blob.scope.startsWith(prefix));
    await deleteScopes(db, [BLOB_STORE], matching.map((blob) => blob.scope));
  } finally { db.close(); }
}

export async function pruneExpiredOfflineStates() {
  const db = await openDatabase();
  try {
    const blobs = await requestValue(
      db.transaction(BLOB_STORE).objectStore(BLOB_STORE).getAll(),
    ) as StoredBlob[];
    const expired = blobs.filter((blob) => isExpired(blob.expiresAt));
    if (!expired.length) return;
    await deleteScopes(db, [BLOB_STORE], expired.map((blob) => blob.scope));
  } finally { db.close(); }
}
