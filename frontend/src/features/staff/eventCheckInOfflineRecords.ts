import type { BadgeReceipt } from "./eventBadges/deskBadgeApi";
import type { OfflineRoster, OfflineRosterRegistration, QueuedCheckIn, SyncOutcome } from "./eventCheckInOfflineApi";
import { openEncryptedDatabase, requestValue, transactionDone, keyFor, encryptBytes, decryptBytes, expired as isExpired } from "../../lib/encryptedIndexedDb";

/**
 * How an event's offline check-in lies on the device (screens-01b-r3 F2). One event has up to three records: the
 * attendee list under `scope` (after a refusal only the guests of unsent check-ins); the guests staff still have to see
 * to under `again|scope` (check in again, or refused), who outlive that list until the server's deadline; and what was never sent under `unsent|scope`, which
 * holds no name. So taking names away is always a delete and needs no storage. A record without `split` was written
 * before that and holds list and work.
 */
const DB_NAME = "spaceworks-event-checkin-v1";
const DB_VERSION = 1;
const KEY_STORE = "keys";
const BLOB_STORE = "blobs";
const WORK = "unsent|";
const AGAIN = "again|";

/** A check-in or badge print that no sign-in can send any more: that guest has to be checked in again (decision 2341). */
export type LostCheckIn = { operation_id: string; checkin_token?: string; registration_id?: number; occurred_at: string };

/** A check-in the server refused, with the code and time this device recorded: only so can staff tell whose it was. */
export type RefusedCheckIn = SyncOutcome & Partial<Pick<LostCheckIn, "checkin_token" | "occurred_at">> & {
  /** The server's deadline when the refusal arrived, set once a newer list has another one: that does not extend it. */
  names_until?: string;
};

export type OfflineCheckInState = {
  roster: OfflineRoster;
  operations: QueuedCheckIn[];
  /** Check-ins the server refused; kept until the person has noted them. */
  conflicts: RefusedCheckIn[];
  lastSyncedAt: string | null;
  /** Badge prints made offline, sent with the next sync (idempotent by operation_id). */
  badgeReceipts?: BadgeReceipt[];
  /** Left by an earlier PIN sign-in of this station; listed until staff tick each guest off. */
  lost?: LostCheckIn[];
  /** The guests of `lost` and `conflicts`, by name. Never part of the list, so nobody is scanned against them. */
  lostGuests?: OfflineRosterRegistration[];
  /**
   * The attendee list is gone (roster expired, signed out, or refused); only unsent work is left (decision 2271).
   * After a refusal `roster.registrations` still names the guests of that work, and nobody else.
   */
  namesRemoved?: true;
  /** The server's last refusal of this unsent work, kept so a reload still says why. */
  refusal?: string;
};

type StoredBlob = { scope: string; expiresAt: string; iv: ArrayBuffer; ciphertext: ArrayBuffer; split?: true };
export type Records = { names?: StoredBlob; work?: StoredBlob; again?: StoredBlob };
type Changes = { names?: OfflineCheckInState | null; work?: OfflineCheckInState | null; again?: OfflineCheckInState | null };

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
  ...state, lostGuests: undefined, namesRemoved: true, roster: { ...state.roster, registrations: [], badges: undefined },
});
export const onlyNames = (roster: OfflineRoster): OfflineCheckInState => ({ roster, operations: [], conflicts: [], lastSyncedAt: null });

type GuestRef = { checkin_token?: string; registration_id?: number };
export const findGuest = (rows: OfflineRosterRegistration[], item: GuestRef) => rows.find(row =>
  item.checkin_token ? row.checkin_token === item.checkin_token : row.registration_id === item.registration_id);

/** A record of these guests and nobody else: it goes at `expires_at`, and at once when the names must leave. */
function onlyGuests(rows: OfflineRosterRegistration[], items: GuestRef[], roster: OfflineRoster, expires_at = roster.sync_deadline): OfflineCheckInState | null {
  const found = new Map(items.map(item => findGuest(rows, item)).filter(row => row !== undefined).map(row => [row.registration_id, row]));
  const registrations = [...found.values()].map(({ registration_id, checkin_token, name, host_waiver_state }) => ({ registration_id, checkin_token, name, host_waiver_state }));
  return registrations.length ? { namesRemoved: true, ...onlyNames({
    ...roster, registrations, badges: undefined, expires_at }) } : null;
}

/** The list record after a refusal. */
export const onlyUnsentGuests = (state: OfflineCheckInState) =>
  onlyGuests(state.roster.registrations, [...state.operations, ...state.badgeReceipts ?? []], state.roster);

/** The refusals beside a newer list: each keeps the deadline it arrived under. */
export const datedConflicts = ({ conflicts, roster }: OfflineCheckInState, newer: OfflineRoster): RefusedCheckIn[] =>
  newer.sync_deadline === roster.sync_deadline ? conflicts
    : conflicts.map(item => ({ ...item, names_until: item.names_until ?? roster.sync_deadline }));

/** Whom staff still have to see to, each with the time until which this device may name them. */
const waiting = (state: OfflineCheckInState, roster = state.roster) => [
  ...(state.lost ?? []).map(({ checkin_token, registration_id }) => ({ guest: { checkin_token, registration_id } as GuestRef, refused: false, until: roster.sync_deadline })),
  ...state.conflicts.map(({ checkin_token, registration_id, names_until }) => ({ guest: { checkin_token, registration_id } as GuestRef, refused: true, until: names_until ?? state.roster.sync_deadline })),
].filter(({ until }) => !isExpired(until));

const byTime = (left: string, right: string) => Date.parse(left) - Date.parse(right);

/** The guests to check in again and the refused ones, whatever becomes of the list; `roster` is a new list whose
 * deadline counts from now on for the guests to check in again. Once the list is gone, a later refusal keeps no
 * further name. The record goes when the last of its guests does; `withoutPassedGuests` takes the others out before. */
export function onlyLostGuests(state: OfflineCheckInState, roster = state.roster) {
  const known = state.lostGuests ?? [];
  const kept = waiting(state, roster).filter(({ guest, refused }) => !refused || !state.namesRemoved || findGuest(known, guest));
  return onlyGuests([...known, ...state.roster.registrations], kept.map(({ guest }) => guest), roster,
    kept.map(({ until }) => until).sort(byTime).at(-1));
}

/** When the next name has to leave this device, for a page that stays open. Null when no more will. */
export function nextNamesDeadline(state: OfflineCheckInState): string | null {
  const { expires_at, sync_deadline } = state.roster;
  const times = [state.namesRemoved || isExpired(expires_at) ? sync_deadline : expires_at, ...waiting(state).map(({ until }) => until)];
  return times.filter(time => !isExpired(time)).sort(byTime)[0] ?? null;
}

export async function readRecords(db: IDBDatabase, scope: string): Promise<Records> {
  const store = db.transaction(BLOB_STORE).objectStore(BLOB_STORE);
  const [names, work, again] = await Promise.all([scope, WORK + scope, AGAIN + scope].map(id => requestValue(store.get(id)))) as [StoredBlob?, StoredBlob?, StoredBlob?];
  return { names, work, again };
}

/** Every event on this device: `[scope, records]`. */
export async function allRecords(db: IDBDatabase): Promise<Array<[string, Records]>> {
  const blobs = await requestValue(db.transaction(BLOB_STORE).objectStore(BLOB_STORE).getAll()) as StoredBlob[];
  const found = new Map<string, Records>();
  for (const blob of blobs) {
    const prefix = [WORK, AGAIN].find(start => blob.scope.startsWith(start)) ?? "";
    const scope = blob.scope.slice(prefix.length);
    found.set(scope, { ...found.get(scope), [prefix === WORK ? "work" : prefix === AGAIN ? "again" : "names"]: blob });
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

/** The records as one state, with the names of the guests staff still have to see to until the server's deadline. */
export async function assemble(db: IDBDatabase, records: Records): Promise<OfflineCheckInState | null> {
  const state = await listAndWork(db, records);
  const again = state?.lost?.length || state?.conflicts.length ? await decode(db, records.again) : undefined;
  if (!state || !again || isExpired(again.roster.expires_at)) return state;
  const still = waiting(state);
  const lostGuests = again.roster.registrations.filter(row => still.some(({ guest }) => findGuest([row], guest)));
  return lostGuests.length ? { ...state, lostGuests } : state;
}

/** The record of `again` without the guests whose own deadline has passed; undefined when nobody has to leave it. */
async function withoutPassedGuests(db: IDBDatabase, records: Records) {
  const stored = await decode(db, records.again);
  const state = stored && await assemble(db, records);
  if (!state || (state.lostGuests?.length ?? 0) === stored.roster.registrations.length) return undefined;
  return state.lostGuests ? onlyLostGuests(state) : null;
}

/** Takes those guests out, starting over while another tab writes in between (P1 F14). False: no room to write the rest. */
export async function dropPassedGuests(db: IDBDatabase, scope: string, records: Records) {
  for (let read = records; ; read = await readRecords(db, scope)) {
    const again = await withoutPassedGuests(db, read);
    if (again === undefined) return true;
    const written = await commit(db, scope, read, { again }).catch(() => null);
    if (written !== false) return written !== null;
  }
}

/** With the attendee list while it is valid, else only what is left to send or note. */
async function listAndWork(db: IDBDatabase, records: Records): Promise<OfflineCheckInState | null> {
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
 * Write or delete (`null`) one or more records, only if nobody replaced what was read. Encryption cannot run inside
 * an IndexedDB transaction, so a second tab may write between our read and our write; every write has a fresh IV,
 * which makes the IV a version number. False means: read again and start over.
 */
export async function commit(db: IDBDatabase, scope: string, previous: Records, next: Changes, allowed: () => boolean = () => true) {
  const changes: Array<{ id: string; key?: CryptoKey; blob?: StoredBlob }> = [];
  for (const [id, state] of [[scope, next.names], [WORK + scope, next.work], [AGAIN + scope, next.again]] as const) {
    if (state === undefined) continue;
    if (state === null) { changes.push({ id }); continue; }
    const key = await keyFor(db, id);
    const encrypted = await encryptBytes(key, new TextEncoder().encode(JSON.stringify(state)).buffer);
    changes.push({ id, key, blob: { scope: id, expiresAt: state.roster.expires_at, split: true, ...encrypted } });
  }
  const transaction = db.transaction([KEY_STORE, BLOB_STORE], "readwrite");
  const done = transactionDone(transaction);
  const keys = transaction.objectStore(KEY_STORE), blobs = transaction.objectStore(BLOB_STORE);
  const [names, work, again] = [scope, WORK + scope, AGAIN + scope].map(id => blobs.get(id) as IDBRequest<StoredBlob | undefined>);
  let written = false;
  again.onsuccess = () => {
    if (!sameBlob(names.result, previous.names) || !sameBlob(work.result, previous.work) || !sameBlob(again.result, previous.again) || !allowed()) return;
    for (const { id, key, blob } of changes) {
      // The key goes in with its record: another tab may have deleted both since we read the key.
      if (key && blob) { keys.put(key, id); blobs.put(blob); } else { keys.delete(id); blobs.delete(id); }
    }
    written = true;
  };
  await done;
  return written;
}
