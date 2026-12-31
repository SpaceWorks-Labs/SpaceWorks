import { i18n } from "../../lib/i18n";
import type { BadgeReceipt } from "./eventBadges/deskBadgeApi";
import type { OfflineRoster, QueuedCheckIn, SyncOutcome } from "./eventCheckInOfflineApi";
import { expired as isExpired } from "../../lib/encryptedIndexedDb";
import {
  allRecords, assemble, commit, datedConflicts, hasLeftovers, onlyLostGuests, onlyNames, onlyUnsentGuests, openDatabase, readRecords, unsentCount, withoutNames, withoutPassedGuests,
  type OfflineCheckInState, type Records, type RefusedCheckIn,
} from "./eventCheckInOfflineRecords";

export { nextNamesDeadline, unsentCount, type OfflineCheckInState } from "./eventCheckInOfflineRecords";

/** No attendee list to scan against: the unsent work can only be sent or removed. */
export function isSendOnly(state: OfflineCheckInState) {
  return Boolean(state.namesRemoved) || isExpired(state.roster.expires_at);
}

export function isPastSyncDeadline(state: OfflineCheckInState) {
  return isExpired(state.roster.sync_deadline);
}

/** A new roster was refused because this device still holds work recorded under the old one. */
export class UnsentCheckInsError extends Error {
  constructor(readonly state: OfflineCheckInState) {
    super(i18n._({ id: "offline.unsent_first", message: "Synchronize first. Check-ins saved on this device have not been sent yet." }));
  }
}

async function withDatabase<T>(work: (db: IDBDatabase) => Promise<T>) {
  const db = await openDatabase();
  try { return await work(db); } finally { db.close(); }
}

/** The records of a state whose list and queue are still in one record, as two. */
const split = (state: OfflineCheckInState | null) => ({
  names: state && !isSendOnly(state) ? onlyNames(state.roster) : null,
  work: hasLeftovers(state) ? withoutNames(state!) : null,
});

type NameRecord = "names" | "again";
/** The attendee list, and the guests to check in again or refused. */
const ALL_NAMES: NameRecord[] = ["names", "again"];

/** Take the attendee list, or all names, off this device. Only a record from before the split needs a write for that. */
async function dropNames(db: IDBDatabase, scope: string, which: NameRecord[] = ["names"]) {
  for (;;) {
    const records = await readRecords(db, scope);
    const there = which.filter(name => records[name]);
    if (!there.length) return;
    const old = there.includes("names") && !records.names!.split ? split(await assemble(db, records)) : {};
    if (await commit(db, scope, records, { ...old, ...Object.fromEntries(there.map(name => [name, null])) })) return;
  }
}

/** What is left without the names. A record that holds nothing to send or note goes too. */
async function leftovers(db: IDBDatabase, scope: string): Promise<OfflineCheckInState | null> {
  for (;;) {
    const records = await readRecords(db, scope);
    const state = await assemble(db, records);
    if (state || !(records.work || records.again)) return state;
    if (await commit(db, scope, records, { work: null, again: null })) return null;
  }
}

/** Read, change and write back as one step, repeated when another tab wrote in between. Null when nothing is stored. */
async function update(scope: string, change: (state: OfflineCheckInState) => void, sendOnlyToo = false): Promise<OfflineCheckInState | null> {
  return withDatabase(async db => {
    for (;;) {
      const records = await readRecords(db, scope);
      const state = await assemble(db, records);
      if (!state || (!sendOnlyToo && isSendOnly(state))) return null;
      const { lost, conflicts } = state;
      change(state);
      const again = state.lost === lost && state.conflicts === conflicts ? {} : { again: onlyLostGuests(state) };
      const work = hasLeftovers(state) || !isSendOnly(state) ? withoutNames(state) : null;
      const next = records.names && !records.names.split ? { ...split(state), work }
        : state.namesRemoved && state.roster.registrations.length ? { names: onlyUnsentGuests(state), work } : { work };
      if (await commit(db, scope, records, { ...next, ...again })) return state;
    }
  });
}

/**
 * Store a downloaded roster. Queued check-ins are only valid with the lease they were recorded under (the
 * server refuses a time before the lease was issued), so while any are unsent the old roster and its queue
 * stay and `UnsentCheckInsError` is thrown (screens-01b F2). Null when `isCurrent` says that the session that asked
 * for the roster is over (screens-01b-r3 F8): it is asked inside the write, so a sign-out cannot slip in between.
 */
export async function saveOfflineRoster(scope: string, roster: OfflineRoster, isCurrent: () => boolean = () => true) {
  return withDatabase(async db => {
    while (isCurrent()) {
      const records = await readRecords(db, scope);
      const stored = await assemble(db, records);
      if (stored && unsentCount(stored)) throw new UnsentCheckInsError(stored);
      // Refusals nobody has noted yet stay beside the new list, named no longer than before it. So do the guests to
      // check in again: the new list leaves out whoever is checked in already (decision 2341).
      const again = stored && onlyLostGuests(stored, roster);
      const next: OfflineCheckInState = { ...onlyNames(roster), conflicts: stored ? datedConflicts(stored, roster) : [],
        ...(stored?.lost ? { lost: stored.lost } : {}), ...(again ? { lostGuests: again.roster.registrations } : {}) };
      if (await commit(db, scope, records, { names: onlyNames(roster), work: hasLeftovers(next) ? withoutNames(next) : null, again }, isCurrent)) return next;
    }
    return null;
  });
}

export async function loadOfflineState(scope: string): Promise<OfflineCheckInState | null> {
  return withDatabase(async db => {
    const state = await assemble(db, await readRecords(db, scope));
    if (state && (!isSendOnly(state) || state.roster.registrations.length)) return state;
    // Names that cannot be removed must not hide the unsent work beside them; the clean-up before this reports them.
    await dropNames(db, scope).catch(() => undefined);
    return await leftovers(db, scope) ?? await adoptUnsent(db, scope);
  });
}

/** A console scope is `session:<context>:<user>%3A<session>%3A<surface>:<resource>`; a station has no account. */
function accountParts(scope: string) {
  const match = /^(session:[^:]+:)([^:%]+%3A)[^:]*(:.+)$/.exec(scope);
  return match ? { context: match[1], account: match[1] + match[2], resource: match[3] } : null;
}

async function leftInOtherSessions(db: IDBDatabase, scope: string, sameAccount: boolean) {
  const own = accountParts(scope);
  if (!own) return [];
  const found: Array<{ scope: string; records: Records; state: OfflineCheckInState }> = [];
  for (const [other, records] of await allRecords(db)) {
    if (other === scope || !other.startsWith(own.context) || !other.endsWith(own.resource)) continue;
    if (other.startsWith(own.account) !== sameAccount) continue;
    const state = await assemble(db, records);
    if (hasLeftovers(state)) found.push({ scope: other, records, state: state! });
  }
  return found;
}

const union = <T extends { operation_id: string }>(left: T[] = [], right: T[] = []) =>
  [...left, ...right.filter(item => !left.some(known => known.operation_id === item.operation_id))];

/**
 * Each sign-in has its own scope, but the server ties a lease to the person, so work left behind by an ended
 * session of the same account is taken over. A tab of the old session may still add to it, so the old record goes
 * only if it is the one that was copied. A crash between the two writes only repeats operation ids, which the server
 * ignores.
 */
async function adoptUnsent(db: IDBDatabase, scope: string): Promise<OfflineCheckInState | null> {
  let from: string | undefined;
  let taken: OfflineCheckInState | null = null;
  for (;;) {
    const left = (await leftInOtherSessions(db, scope, true)).find(item => !from || item.scope === from);
    if (!left) return taken;
    from = left.scope;
    const own = await readRecords(db, scope);
    const mine = await assemble(db, own);
    if (mine && !taken) return mine;
    const state = withoutNames({ ...left.state, operations: union(mine?.operations, left.state.operations),
      badgeReceipts: union(mine?.badgeReceipts, left.state.badgeReceipts), conflicts: union(mine?.conflicts, left.state.conflicts) });
    if (!await commit(db, scope, own, { work: state })) continue;
    taken = state;
    if (await commit(db, left.scope, left.records, { names: null, work: null, again: null })) return state;
  }
}

/** Unsent work of this event that only another account on this device can send. */
export async function countUnsentOfOtherAccounts(scope: string) {
  return withDatabase(async db =>
    (await leftInOtherSessions(db, scope, false)).reduce((sum, item) => sum + unsentCount(item.state), 0));
}

/** Offline check-in was switched off for the event: every name goes, unsent work stays. */
export async function removeOfflineNames(scope: string) {
  await withDatabase(db => dropNames(db, scope, ALL_NAMES));
}

/** The attendee list goes, except the names of the guests whose check-ins were not sent (decision 2341). */
async function keepUnsentGuests(scope: string, change: (state: OfflineCheckInState) => void): Promise<OfflineCheckInState | null> {
  return withDatabase(async db => {
    for (;;) {
      const records = await readRecords(db, scope);
      const state = await assemble(db, records);
      if (!state || !hasLeftovers(state)) {
        if (await commit(db, scope, records, { names: null, work: null, again: null })) return null;
        continue;
      }
      change(state);
      const names = onlyUnsentGuests(state), again = onlyLostGuests(state), work = withoutNames(state);
      const shown = { ...work, lostGuests: again?.roster.registrations, roster: { ...work.roster, registrations: names?.roster.registrations ?? [] } };
      const written = await commit(db, scope, records, { names, work, again }).catch(() => null);
      if (written) return shown;
      if (written === null) {
        // Full storage: the list still goes, and the names are at least shown now.
        await dropNames(db, scope);
        return shown;
      }
    }
  });
}

/** The server refused this device: remove the attendee list, keep unsent work with its guests and the reason. */
export async function refuseOfflineState(scope: string, reason: string): Promise<OfflineCheckInState | null> {
  return keepUnsentGuests(scope, state => { state.refusal = reason; });
}

/**
 * A new PIN sign-in at the station. The server ties a lease to the sign-in that downloaded it, so what the earlier one
 * did not send can never be sent: it becomes a list of guests to check in again, and a new roster can be downloaded.
 */
export async function startNewStationSignIn(scope: string): Promise<void> {
  await keepUnsentGuests(scope, state => {
    state.lost = [...state.lost ?? [],
      ...state.operations.map(({ operation_id, checkin_token, reported_occurred_at }) => ({ operation_id, checkin_token, occurred_at: reported_occurred_at })),
      ...(state.badgeReceipts ?? []).map(({ operation_id, registration_id, printed_at }) => ({ operation_id, registration_id, occurred_at: printed_at }))];
    state.operations = [];
    state.badgeReceipts = [];
    delete state.refusal;
  });
}

/** Staff have dealt with this guest. */
export async function tickOffLost(scope: string, operationId: string) {
  await update(scope, state => { state.lost = state.lost?.filter(item => item.operation_id !== operationId); }, true);
}

const rosterExpired = () => new Error(i18n._({ id: "offline.dc24a771fe3d", message: "The offline roster expired. Download it again." }));

export async function queueOfflineCheckIn(scope: string, operation: QueuedCheckIn) {
  const state = await update(scope, current => { current.operations.push(operation); });
  if (!state) throw rosterExpired();
  return state;
}

export async function queueBadgeReceipt(scope: string, receipt: BadgeReceipt) {
  const state = await update(scope, current => { current.badgeReceipts = [...(current.badgeReceipts ?? []), receipt]; }, true);
  if (!state) throw rosterExpired();
  return state;
}

export async function applySyncResults(scope: string, outcomes: SyncOutcome[], recordedAt: string, sentReceipts: BadgeReceipt[] = []) {
  const completed = new Set(outcomes.map((item) => item.operation_id));
  const sent = new Set(sentReceipts.map((item) => item.operation_id));
  return update(scope, state => {
    // Results of an earlier batch come again with the next one, when their check-ins have left the queue already.
    const recorded = new Map<string, Omit<RefusedCheckIn, keyof SyncOutcome>>([
      ...state.operations.map(item => [item.operation_id, { checkin_token: item.checkin_token, occurred_at: item.reported_occurred_at }] as const),
      ...state.conflicts.map(({ operation_id, checkin_token, occurred_at, names_until }) => [operation_id, { checkin_token, occurred_at, names_until }] as const)]);
    state.operations = state.operations.filter((item) => !completed.has(item.operation_id));
    state.badgeReceipts = (state.badgeReceipts ?? []).filter((item) => !sent.has(item.operation_id));
    state.conflicts = union(state.conflicts.filter((item) => !completed.has(item.operation_id)),
      outcomes.filter((item) => !["applied", "duplicate_operation"].includes(item.outcome)).map((item) => ({ ...item, ...recorded.get(item.operation_id) })));
    state.lastSyncedAt = recordedAt;
    delete state.refusal;
  }, true);
}

/** The person has noted these refused check-ins; one that another tab added since stays. */
export async function noteConflicts(scope: string, noted: SyncOutcome[]) {
  const ids = new Set(noted.map(item => item.operation_id));
  await update(scope, state => { state.conflicts = state.conflicts.filter(item => !ids.has(item.operation_id)); }, true);
}

/** Everything of this event goes, unsent work included: only on the person's word. */
export async function wipeOfflineState(scope: string) {
  await withDatabase(async db => {
    while (!await commit(db, scope, await readRecords(db, scope), { names: null, work: null, again: null })) { /* another tab wrote: again */ }
  });
}

/** Names first and each event by itself, so one that fails keeps no other event's names here. */
async function sweep(chosen: (scope: string, records: Records) => NameRecord[]) {
  await withDatabase(async db => {
    const failures: unknown[] = [];
    for (const [scope, records] of await allRecords(db)) {
      const which = chosen(scope, records);
      if (!which.length) continue;
      await dropNames(db, scope, which).catch((cause: unknown) => { failures.push(cause); });
      await leftovers(db, scope).catch(() => null);
    }
    if (failures.length) throw failures[0];
  });
}

/** Sign-out and session expiry: attendee names go, unsent work waits for the same account (decision 2271). */
export async function wipeOfflineScopes(prefix: string) {
  await sweep(scope => scope.startsWith(prefix) ? ALL_NAMES : []);
}

/** Runs when the app starts and in the service worker. A record from before the split is split here, while there is room. */
export async function pruneExpiredOfflineStates() {
  /** No room to write the record without the guests whose time is over: then all its names go. */
  const full = new Set<string>();
  await withDatabase(async db => {
    for (const [scope, records] of await allRecords(db)) {
      const again = await withoutPassedGuests(db, records);
      if (again !== undefined) await commit(db, scope, records, { again }).catch(() => full.add(scope));
    }
    for (const [scope, records] of await allRecords(db)) {
      if (!records.names || records.names.split || isExpired(records.names.expiresAt)) continue;
      const state = await assemble(db, records);
      if (state) await commit(db, scope, records, split(state)).catch(() => false);
    }
  });
  await sweep((scope, records) => ALL_NAMES.filter(name => records[name] && (isExpired(records[name].expiresAt) || (name === "again" && full.has(scope)))));
}
