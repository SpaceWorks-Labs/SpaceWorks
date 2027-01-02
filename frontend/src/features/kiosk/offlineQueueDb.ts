import { i18n } from "../../lib/i18n";
import {
  openEncryptedDatabase, requestValue, transactionDone, readKey,
  encryptBytes, decryptBytes, deleteScopes, expired,
  type Ciphertext,
} from "../../lib/encryptedIndexedDb";
import { KIOSK_DB, queueDeadline, unsyncedCommands, type OfflineQueue } from "./offlineQueueTypes";

export type StoredRecord = Ciphertext & { scope: string; id: string; expiresAt: string; bytes: number };
export const openQueueDb = () => openEncryptedDatabase(KIOSK_DB, 1, [
  { name: "keys" }, { name: "records", keyPath: "scope" }, { name: "evidence", keyPath: "id" },
]);
export const aad = (scope: string, kind: string, id: string) => JSON.stringify([KIOSK_DB, 1, scope, kind, id]);

export async function withQueueLock<T>(task: () => Promise<T>): Promise<T> {
  if (!navigator.locks) throw new Error(i18n._({ id: "offline.a2283dc52a9b", message: "Offline storage is unavailable. Continue online on this browser." }));
  return navigator.locks.request(`${KIOSK_DB}:storage`, task);
}

export function withReplayLock<T>(scope: string, task: () => Promise<T>): Promise<T> {
  if (!navigator.locks) throw new Error(i18n._({ id: "offline.8f17b4376e28", message: "Offline replay is unavailable on this browser." }));
  return navigator.locks.request(`${KIOSK_DB}:replay:${scope}`, task);
}

class QueueIntegrityError extends Error {}

async function decodeWithKey(key: CryptoKey, row: StoredRecord): Promise<OfflineQueue> {
  const bytes = await decryptBytes(key, row, aad(row.scope, "queue", row.id));
  const state = JSON.parse(new TextDecoder().decode(bytes)) as OfflineQueue;
  if (state.version !== 1 || state.scope !== row.scope || row.id !== state.lease.lease_id
      || row.expiresAt !== queueDeadline(state)) throw new QueueIntegrityError(i18n._({ id: "offline.73b6c75a9ca8", message: "Offline queue integrity check failed." }));
  return state;
}

export async function decodeQueue(db: IDBDatabase, row: StoredRecord) {
  const key = await readKey(db, row.scope);
  return key ? decodeWithKey(key, row) : null;
}

/** Isolate unreadable records while enumerating scopes under the storage lock. */
export async function decodeListedQueue(db: IDBDatabase, row: StoredRecord) {
  const key = await readKey(db, row.scope);
  if (key) {
    try { return await decodeWithKey(key, row); }
    catch (error) {
      const unreadableCiphertext = error instanceof DOMException && ["OperationError", "DataError"].includes(error.name);
      if (!(unreadableCiphertext || error instanceof SyntaxError || error instanceof TypeError
        || error instanceof RangeError || error instanceof QueueIntegrityError)) throw error;
    }
  }
  await deleteScopes(db, ["records", "evidence"], [row.scope]);
  console.warn("Discarded an unreadable encrypted kiosk queue.");
  return null;
}

/** An expired queue is kept while it holds unsynced commands (and their photos) for staff
 *  recovery; only a fully synced or explicitly discarded queue is pruned (decision 2128). */
export async function readQueue(db: IDBDatabase, scope: string) {
  const row = await requestValue(db.transaction("records").objectStore("records").get(scope)) as StoredRecord | undefined;
  if (!row) return null;
  if (!expired(row.expiresAt)) return decodeQueue(db, row);
  return keepIfUnsynced(db, row, await decodeListedQueue(db, row));
}

export async function keepIfUnsynced(db: IDBDatabase, row: StoredRecord, state: OfflineQueue | null) {
  if (state && unsyncedCommands(state).length) return state;
  await deleteScopes(db, ["records", "evidence"], [row.scope]);
  return null;
}

export async function encodeQueue(key: CryptoKey, state: OfflineQueue): Promise<StoredRecord> {
  const encrypted = await encryptBytes(key, new TextEncoder().encode(JSON.stringify(state)).buffer,
    aad(state.scope, "queue", state.lease.lease_id));
  return { ...encrypted, scope: state.scope, id: state.lease.lease_id,
    expiresAt: queueDeadline(state), bytes: encrypted.ciphertext.byteLength };
}

export async function writeQueue(db: IDBDatabase, row: StoredRecord, evidence?: StoredRecord) {
  const transaction = db.transaction(["records", "evidence"], "readwrite");
  const done = transactionDone(transaction);
  transaction.objectStore("records").put(row);
  if (evidence) transaction.objectStore("evidence").add(evidence);
  await done;
}
