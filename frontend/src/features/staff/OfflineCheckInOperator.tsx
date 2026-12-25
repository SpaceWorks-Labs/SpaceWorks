import { prefersReducedMotion } from "../../lib/motion";
import { ph, plural, t } from "@lingui/core/macro";
import { offlineAccountScope } from "../../lib/api/sessionTokens";
import { useCallback, useEffect, useRef, useState } from "react";

import { usePrintReceipts } from "../../components/card-print";
import { ActionControl, DangerZone, ScanWorkbench } from "../../components/ui";
import { isSurfaceOff, StructuredApiError } from "../../lib/api";
import { DeskPrintSheet } from "./eventBadges/DeskPrintSheet";
import type { BadgeReceipt, DeskBadge, DeskBundle, DeskResponse } from "./eventBadges/deskBadgeApi";
import { waiverStateLabel } from "./checkInLabels";
import type {
  OfflineRoster,
  ScannedGuest,
  QueuedCheckIn,
  SyncResponse,
} from "./eventCheckInOfflineApi";
import {
  applySyncResults,
  countUnsentOfOtherAccounts,
  isPastSyncDeadline,
  isSendOnly,
  loadOfflineState,
  noteConflicts,
  pruneExpiredOfflineStates,
  queueBadgeReceipt,
  queueOfflineCheckIn,
  refuseOfflineState,
  removeOfflineNames,
  saveOfflineRoster,
  tickOffLost,
  UnsentCheckInsError,
  unsentCount,
  wipeOfflineState,
  type OfflineCheckInState,
} from "./eventCheckInOfflineStore";
import { hasLeftovers, withoutNames } from "./eventCheckInOfflineRecords";
import { namesStillHere } from "./offlineAttendeeCleanup";
import { findScanned } from "./offlineScanMatch";
import { CheckInAgain, RefusedCheckIns, RosterStatus, UnsentWork } from "./OfflineCheckInParts";

const FOCUS = "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus";
const SYNC_BATCH = 200;
/** The server takes nothing more from this person: 404 is its answer to somebody without any staff role (unit-scope-wider-1-r3 F2). */
const turnedAway = (cause: unknown): cause is StructuredApiError => cause instanceof StructuredApiError && [403, 404, 410].includes(cause.status);

export function OfflineCheckInOperator({
  scope: resourceScope,
  download,
  synchronize,
  onSynchronized,
  autoDownload = false,
  fetchBadge,
  switchedOff = false,
  explain = (cause) => cause instanceof StructuredApiError && cause.status === 404 && !isSurfaceOff(cause) ? t`You can no longer check guests in for this event. Ask its organizer.` : cause instanceof Error ? cause.message : undefined,
}: {
  scope: string;
  download: () => Promise<OfflineRoster>;
  synchronize: (roster: OfflineRoster, operations: QueuedCheckIn[], receipts: BadgeReceipt[]) => Promise<SyncResponse>;
  onSynchronized?: () => void | Promise<void>;
  autoDownload?: boolean;
  /** Online fallback for a badge the downloaded roster does not carry (station or desk route). */
  fetchBadge?: (registrationId: number, code: string) => Promise<DeskResponse>;
  /** Offline check-in is off for this event: no attendee list is kept, and only leftovers are shown. */
  switchedOff?: boolean;
  /** The door station puts every failure in its own words; it never shows the server's text. */
  explain?: (cause: unknown, step: "download" | "send" | "save") => string | undefined;
}) {
  const scope = resourceScope.startsWith("staff:") ? offlineAccountScope(resourceScope) : resourceScope;
  const [state, setState] = useState<OfflineCheckInState | null>(null);
  const [resolved, setResolved] = useState<ScannedGuest | null>(null);
  const [printing, setPrinting] = useState<{ badge: DeskBadge; bundle: DeskBundle } | null>(null);
  const receipts = usePrintReceipts<{ registration_id: number; method: "offline"; stock?: string; role?: string }>({
    queue: async (receipt) => setState(await queueBadgeReceipt(scope, receipt as BadgeReceipt)) });
  const [scanning, setScanning] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [storageProblem, setStorageProblem] = useState<string | null>(null);
  const [online, setOnline] = useState(navigator.onLine);
  const [autoAttempted, setAutoAttempted] = useState(false);
  // False until the stored state has been read once: auto-download must not mistake "not loaded yet" for "nothing stored".
  const [loaded, setLoaded] = useState(false);
  /** Null until the store was read: nothing is said about it before that (screens-01b-r5 F1). */
  const [others, setOthers] = useState<number | null>(null);
  const confirming = useRef(false);
  const resolvedRef = useRef<HTMLDivElement>(null);
  const workbenchRef = useRef<HTMLDivElement>(null);
  const titleRef = useRef<HTMLHeadingElement>(null);
  // aud-a11y F7: the scroll is instant for someone who asked the OS for reduced motion.
  useEffect(() => { if (resolved) resolvedRef.current?.scrollIntoView?.({ block: "nearest", behavior: prefersReducedMotion() ? "auto" : "smooth" }); }, [resolved]);
  useEffect(() => { if (scanning) workbenchRef.current?.scrollIntoView?.({ block: "start", behavior: prefersReducedMotion() ? "auto" : "smooth" }); }, [scanning]);

  // A download may end after the person signed out or the station was locked: that roster belongs to nobody here.
  const mounted = useRef(true);
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; }; }, []);
  const isCurrent = useCallback(() => resourceScope.startsWith("staff:")
    ? offlineAccountScope(resourceScope) === scope : mounted.current, [resourceScope, scope]);

  const refresh = useCallback(async () => {
    // A clean-up that fails is said on screen and never hides what is still stored (screens-01b-r4 F1).
    let problem: string | null = null;
    const namesStay = () => { problem = namesStillHere(); };
    await pruneExpiredOfflineStates().catch(namesStay);
    if (switchedOff) { setResolved(null); setScanning(false); await removeOfflineNames(scope).catch(namesStay); }
    try {
      const stored = await loadOfflineState(scope);
      setState(!switchedOff || !stored ? stored : hasLeftovers(stored) ? withoutNames(stored) : null);
      setLoaded(true);
      setOthers(await countUnsentOfOtherAccounts(scope));
    } catch { problem = t`The check-ins stored on this device could not be read. Reload the page to try again.`; }
    setStorageProblem(problem);
  }, [scope, switchedOff]);

  const downloadNow = useCallback(async () => {
    setBusy(true); setError(null);
    try {
      // Another tab may have queued work this page has not read yet, so ask the store, not the screen.
      const stored = await loadOfflineState(scope);
      if (stored && unsentCount(stored)) throw new UnsentCheckInsError(stored);
      const saved = await saveOfflineRoster(scope, await download(), isCurrent);
      if (saved) setState(saved);
    } catch (cause) {
      if (cause instanceof UnsentCheckInsError) setState(cause.state);
      else if (turnedAway(cause) || (cause instanceof StructuredApiError && cause.status === 400)) {
        setState(await refuseOfflineState(scope, explain(cause, "download") ?? cause.message)); setResolved(null); setScanning(false);
      }
      setError(explain(cause, "download") ?? t`Could not download roster.`);
    }
    finally { setBusy(false); }
  }, [download, explain, isCurrent, scope]);

  useEffect(() => { void refresh(); }, [refresh]);
  // A page left open past the roster's expiry, and later past the server's deadline, drops the names that go then.
  const expiresAt = !state ? null : !isSendOnly(state) ? state.roster.expires_at : isPastSyncDeadline(state) ? null : state.roster.sync_deadline;
  useEffect(() => {
    if (!expiresAt) return;
    const timer = window.setTimeout(() => { setResolved(null); setScanning(false); void refresh(); }, Math.min(Math.max(Date.parse(expiresAt) - Date.now() + 1000, 0), 2 ** 31 - 1));
    return () => window.clearTimeout(timer);
  }, [expiresAt, refresh]);
  useEffect(() => {
    const visibility = () => { if (!document.hidden) void refresh(); };
    const connection = () => setOnline(navigator.onLine);
    document.addEventListener("visibilitychange", visibility);
    window.addEventListener("online", connection);
    window.addEventListener("offline", connection);
    return () => {
      document.removeEventListener("visibilitychange", visibility);
      window.removeEventListener("online", connection);
      window.removeEventListener("offline", connection);
    };
  }, [refresh]);
  useEffect(() => {
    // Guests to check in again need a new list to be scanned against (decision 2341).
    if (autoDownload && loaded && (!state || (state.lost?.length && isSendOnly(state) && !unsentCount(state))) && !busy && !autoAttempted) {
      setAutoAttempted(true);
      void downloadNow();
    }
  }, [autoAttempted, autoDownload, busy, downloadNow, loaded, state]);

  async function handleScan(value: string) {
    setScanning(false); setError(null);
    if (!state || isSendOnly(state)) {
      setError(t`The offline roster expired. Download it again.`); void refresh(); return;
    }
    let match = await findScanned(state.roster, value);
    if (!match && navigator.onLine) {
      // Someone added after the roster was downloaded: refresh it, but only when nothing is waiting to sync
      // (a new lease would strand queued check-ins and prints).
      if (state.operations.length || state.badgeReceipts?.length) { setError(t`Synchronize first, then refresh the roster to include people added since it was downloaded.`); return; }
      try { const fresh = await saveOfflineRoster(scope, await download(), isCurrent); if (!fresh) return; setState(fresh); match = await findScanned(fresh.roster, value); } catch (cause) { if (turnedAway(cause)) { setResolved(null); setState(await refuseOfflineState(scope, explain(cause, "download") ?? cause.message)); setError(explain(cause, "download") ?? cause.message); return; } }
    }
    if (!match) { setError(t`That is not a check-in code for this event.`); return; }
    setResolved(match);
  }

  /** One person, one operation: a double tap must not queue a second check-in (screens-01b F18). */
  async function confirmOnce() {
    if (confirming.current) return;
    confirming.current = true;
    try { await confirm(); } finally { confirming.current = false; }
  }

  async function confirm() {
    if (!resolved || !state) return;
    const now = new Date();
    if (now < new Date(state.roster.issued_at) || now < new Date(state.roster.scan_opens_at)) {
      setError(t`Check the device time and download a current roster before recording attendance.`); return;
    }
    if (now > new Date(state.roster.expires_at)) {
      setError(t`The offline roster expired. Download it again.`); return;
    }
    if (now > new Date(state.roster.scan_closes_at)) {
      setError(t`The event check-in window has closed.`); return;
    }
    const operation: QueuedCheckIn = {
      operation_id: crypto.randomUUID(),
      checkin_token: resolved.checkin_token,
      reported_occurred_at: now.toISOString(),
    };
    try {
      setState(await queueOfflineCheckIn(scope, operation));
      // The roster carries the badge and the designs when the badge desk is on: print offline.
      if (resolved.badge && state.roster.badges) setPrinting({ badge: resolved.badge, bundle: state.roster.badges });
      else if (fetchBadge && navigator.onLine) {
        // The roster has no badge for this person (card issued after the download): ask the server.
        try { const fresh = await fetchBadge(resolved.registration_id, resolved.checkin_token); if (fresh.badge) setPrinting({ badge: fresh.badge, bundle: fresh }); } catch { /* no badge desk or quota: skip printing */ }
      }
      setResolved(null);
    } catch (cause) {
      setError(explain(cause, "save") ?? t`Could not queue attendance.`);
    }
  }

  async function syncNow() {
    if (!unsentCount(state)) return;
    setBusy(true); setError(null);
    const results: SyncResponse["results"] = [];
    const sentReceipts: BadgeReceipt[] = [];
    try {
      // The stored queue also holds what a second tab recorded.
      const queued = await loadOfflineState(scope);
      if (!queued) { setState(null); throw new Error(t`The offline roster expired. Download it again.`); }
      const queuedReceipts = queued.badgeReceipts ?? [];
      // The server refuses more than 200 operations or receipts per request, so a long offline queue goes in
      // sequential batches. Each confirmed batch is removed from local state at once: a later failure keeps
      // only the unsent and failed work, and nothing confirmed is sent twice.
      const batches = Math.max(Math.ceil(queued.operations.length / SYNC_BATCH), Math.ceil(queuedReceipts.length / SYNC_BATCH));
      for (let index = 0; index < batches; index += 1) {
        const from = index * SYNC_BATCH;
        const receiptBatch = queuedReceipts.slice(from, from + SYNC_BATCH);
        const response = await synchronize(queued.roster, queued.operations.slice(from, from + SYNC_BATCH), receiptBatch);
        results.push(...response.results); sentReceipts.push(...receiptBatch);
        setState(await applySyncResults(scope, results, response.recorded_at, sentReceipts));
      }
      await onSynchronized?.();
    } catch (cause) {
      // Only a revoked or expired lease invalidates the whole device; a refused batch (400) keeps the queue.
      if (turnedAway(cause) || (cause instanceof StructuredApiError && cause.code === "checkin_lease_window_changed")) {
        setState(await refuseOfflineState(scope, explain(cause, "send") ?? cause.message)); setResolved(null); setScanning(false); setPrinting(null);
      }
      setError(explain(cause, "send") ?? t`Could not synchronize check-ins.`);
      if (results.length || sentReceipts.length) void onSynchronized?.();
    } finally { setBusy(false); }
  }

  async function noted() {
    if (!state) return;
    await noteConflicts(scope, state.conflicts);
    await refresh();
  }

  async function tickOff(operationId: string) {
    try { await tickOffLost(scope, operationId); await refresh(); }
    catch (cause) { setError(explain(cause, "save") ?? t`Could not save this. Try again.`); }
  }

  async function wipe() {
    await wipeOfflineState(scope);
    setResolved(null); setScanning(false); setError(null);
    await refresh();
  }

  const unsent = unsentCount(state);
  const sendOnly = state !== null && isSendOnly(state);
  const tooLate = state !== null && isPastSyncDeadline(state);
  if (switchedOff && !state && !others && !storageProblem) return null;
  return <section className="mt-3 rounded-lg border border-line bg-panel p-3" aria-labelledby={`${scope}-offline-title`}>
    <div className="flex flex-wrap items-start justify-between gap-2">
      <div><h4 ref={titleRef} tabIndex={-1} id={`${scope}-offline-title`} className="font-semibold text-ink">{t`Offline-ready check-in`}</h4><p className="text-xs text-muted">{online ? t`Online · attendee names are encrypted on this device.` : t`Offline · attendee names are encrypted on this device.`}</p></div>
      {switchedOff ? null : <ActionControl className={FOCUS} action={{ label: state && !sendOnly ? t`Refresh roster` : t`Download roster`, onClick: () => { void downloadNow(); }, disabled: busy || unsent > 0,
        disabledReason: !unsent || busy ? undefined : tooLate ? t`Remove the unsent check-ins from this device first.` : t`Synchronize first. Check-ins saved on this device have not been sent yet.` }} />}
    </div>
    {state ? <div className="mt-3 grid gap-2 text-sm">
      <CheckInAgain state={state} onDone={tickOff} panelHeading={titleRef} />
      {sendOnly ? <UnsentWork state={state} tooLate={tooLate} switchedOff={switchedOff} /> : <>
        <RosterStatus expiresAt={state.roster.expires_at} queued={state.operations.length} lastSyncedAt={state.lastSyncedAt} />
        <p className="text-xs text-muted">{t`Keep this page open while disconnected. Closing or reloading cannot reopen it offline in this release.`}</p></>}
      <div className="flex flex-wrap gap-2">
        {sendOnly ? null : <button type="button" className={`desk-button-primary ${FOCUS}`} onClick={() => setScanning(true)}>{t`Scan offline`}</button>}
        {tooLate || (sendOnly && !unsent) ? null : <button type="button" className={`desk-button ${FOCUS}`} disabled={!online || busy || !(state.operations.length || state.badgeReceipts?.length)} onClick={syncNow}>{t`Synchronize`}</button>}
      </div>
      <p aria-live="polite" className="sr-only">{plural(ph({ queuedCount: state.operations.length }), { one: "# queued check-in.", other: "# queued check-ins." })} {plural(ph({ conflictCount: state.conflicts.length }), { one: "# conflict.", other: "# conflicts." })}</p>
      {state.conflicts.length ? <RefusedCheckIns conflicts={state.conflicts} onNoted={() => { void noted(); }} /> : null}
    </div> : storageProblem || others !== 0 ? null : <p className="mt-3 text-sm text-muted">{t`No attendee list for this event is stored on this device.`}</p>}
    {storageProblem ? <p className="mt-3 text-sm text-danger" role="alert">{storageProblem}</p> : null}
    {others ? <p className="mt-3 rounded-md border border-warn bg-warn-soft p-2 text-sm text-warn-ink">{plural(ph({ othersCount: others }), {
      one: "# check-in recorded under another account is still on this device. Sign in with that account to send it.",
      other: "# check-ins recorded under another account are still on this device. Sign in with that account to send them." })}</p> : null}
    {/* The guest is standing at the door: name large, Confirm full-width on a phone, and the card
        scrolled into view because the scan happens further down the page. */}
    {resolved ? <div ref={resolvedRef} className="mt-3 scroll-mb-[calc(var(--shell-bottom-tabs,0px)+env(safe-area-inset-bottom)+1rem)] rounded-md border border-line p-3"><p className="break-words text-lg font-semibold text-ink">{resolved.name || t`The ticket is valid. This guest is outside your unit, so no name is shown.`}</p><p className="text-sm text-muted">{t`Waiver: ${ph({ waiverStateLabel: waiverStateLabel(resolved.host_waiver_state) })}`}</p><div className="mt-3 grid gap-2 sm:flex sm:flex-wrap"><button className={`desk-button-primary min-h-12 ${FOCUS}`} type="button" onClick={() => { void confirmOnce(); }}>{t`Confirm attendance`}</button><button className={`desk-button ${FOCUS}`} type="button" onClick={() => setResolved(null)}>{t`Cancel`}</button></div></div> : null}
    {printing ? <DeskPrintSheet badge={printing.badge} bundle={printing.bundle} onSkip={() => setPrinting(null)}
      onPrinted={(info) => receipts.record({ registration_id: printing.badge.registration_id, method: "offline", ...info })} /> : null}
    {error ? <p className="mt-3 text-sm text-danger" role="alert">{error}</p> : null}
    {scanning ? <div ref={workbenchRef} className="mt-3"><ScanWorkbench onFind={handleScan} onScan={handleScan} searchLabel={t`Find an offline check-in code`} controls={<button className="desk-button" type="button" onClick={() => setScanning(false)}>{t`Done`}</button>} /></div> : null}
    {state && !sendOnly ? <DangerZone title={t`Remove offline attendee data`} consequence={t`The roster and unsynchronized attendance on this device will be removed.`} action={{ label: t`Wipe attendee data`, onClick: wipe, confirm: { title: t`Wipe attendee data from this device?`, message: t`The roster and any check-ins not yet synced are removed from this device. This can't be undone.` } }} /> : null}
    {sendOnly && unsent ? <DangerZone title={t`Remove unsent check-ins`} consequence={t`These check-ins were never recorded on the server. Check those guests in again before you remove them.`} action={{ label: t`Remove unsent check-ins`, onClick: wipe, confirm: { title: t`Remove the unsent check-ins from this device?`, message: t`The server never received them, so those guests do not count as checked in. This can't be undone.` } }} /> : null}
  </section>;
}
