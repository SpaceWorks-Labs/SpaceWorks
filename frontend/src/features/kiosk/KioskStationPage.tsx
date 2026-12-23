import { ph, t } from "@lingui/core/macro";
import { useCallback, useEffect, useState } from "react";
import { useLocation, useParams, useSearchParams } from "react-router-dom";

import { KioskLayout } from "../../components/layouts";
import { Callout } from "../../components/ui";
import { KioskOnlineHandover } from "./KioskOnlineHandover";
import { KioskOnlineScanner } from "./KioskOnlineScanner";
import {
  endKioskSession, kioskConnectionError, kioskOperationError,
  startKioskSession,
  takeOperatorLease,
  type KioskBootstrap,
  type KioskLease,
} from "./kioskApi";
import { enterKioskMode, useIdleReset } from "./kioskSession";
import { useKioskQueue } from "./useKioskQueue";
import { KioskOfflineHandover } from "./KioskOfflineHandover";
import { KioskReplayCorrection } from "./KioskReplayCorrection";
import { KeptHandoverLists, KioskUnsavedHandovers, UnsavedHandoversNotice } from "./KioskUnsavedHandovers";
import { queueExpired, unsyncedCommands } from "./offlineQueueTypes";
import { LiveStatus } from "../../components/ui/LiveStatus";

// Only an online-obtained lease and selected package can survive an offline reload.
// Reset destroys encrypted local work; the cookie and human grant remain server-owned.
export function KioskStationPage({ token }: { token?: string } = {}) {
  const params = useParams();
  const slug = params.slug;
  // `token` lets the shared /kiosk/:kioskId route (kioskRoutes.tsx) hand over the id it already told apart from a desk slug.
  const stationToken = token ?? params.stationToken ?? "";
  const location = useLocation();
  const [searchParams] = useSearchParams();
  const recoveryId = searchParams.get("recovery");
  const [session, setSession] = useState<KioskBootstrap | null>(() => {
    const opened = location.state?.kiosk as { token: string; session: KioskBootstrap } | undefined;
    return opened?.token === stationToken ? opened.session : null;
  });
  const [lease, setLease] = useState<KioskLease | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [shiftRetryable, setShiftRetryable] = useState(false);
  const [shiftPending, setShiftPending] = useState(false);
  const [pending, setPending] = useState(false);
  const [continuing, setContinuing] = useState(false);
  const [resetRequested, setResetRequested] = useState(false);
  const [keptPhoto, setKeptPhoto] = useState<File | null>(null);
  const offline = useKioskQueue(stationToken, slug, recoveryId);
  const { reset: resetOffline, setQueue: setOfflineQueue } = offline;
  // An expired kept queue grants nothing: the station asks for the PIN and a fresh shift (decision 2128).
  const expiredQueue = offline.queue && queueExpired(offline.queue) ? offline.queue : null;
  const authorityQueue = expiredQueue ? null : offline.queue;
  const activeSession = session ?? authorityQueue?.session ?? null;
  const activeLease = lease ?? authorityQueue?.lease ?? null;
  const queueMode = Boolean(authorityQueue && (!offline.online || offline.restored || continuing));
  const hasCommands = Boolean(offline.queue?.commands.length);
  // A plain lock keeps every unsynced queue (`reset(false)`). A kept (expired or stopped) queue grants nothing, so it
  // never makes the lock ask (persona-fx-lending-r3 F2). Unsynced work in any live queue, selected or not, asks: keeping
  // it would let a reload restore that shift without the PIN (persona-fx-lending-r4 F1).
  const keptCount = offline.keptQueues.reduce((sum, item) => sum + unsyncedCommands(item).length, 0);
  const lockNeedsConfirm = Boolean(authorityQueue && unsyncedCommands(authorityQueue).length)
    || offline.pendingOnDevice > keptCount;
  // One account per person: the station runs in the operator's own (person) session.
  const contextReady = Boolean(slug) || Boolean(activeSession);

  useEffect(() => {
    if (offline.restored && !offline.queue) { setSession(null); setLease(null); }
  }, [offline.restored, offline.queue]);

  // Only `confirmed` (the destructive dialog's "Discard") deletes unsynced work; any other lock keeps it.
  // The lock always ends the shift: if local storage fails, only the in-memory queue is dropped (nothing stored is
  // deleted), the server session still ends, and the failure is rethrown for the PIN screen (persona-fx-lending-r4 F2).
  const lock = useCallback(async (confirmed = false) => {
    let failure: { error: unknown } | null = null;
    try { await resetOffline(confirmed); } catch (error) { failure = { error }; setOfflineQueue(null); }
    setSession(null); setLease(null);
    setContinuing(false); setResetRequested(false);
    try { await endKioskSession(stationToken); } catch { /* the signed cookie still expires */ }
    if (failure) throw failure.error;
  }, [stationToken, resetOffline, setOfflineQueue]);
  const idle = useIdleReset(Boolean(activeSession), activeLease?.expires_at ?? activeSession?.session_expires_at, () => {
    // Idle never discards pending captures silently. Authority expiry is pruned by
    // the store; the UI requests an explicit destructive reset for unexpired work.
    if (lockNeedsConfirm) setResetRequested(true);
    else void lock().catch(() => setError(t`Local reset failed. Close this kiosk and reconnect.`));
  });

  async function unlock(pin: string) { setPending(true); setError(null);
    try { setSession(await startKioskSession(stationToken, pin, slug)); }
    catch (failure) { setError(kioskConnectionError(failure) ?? t`The Station PIN is invalid or this kiosk is not enabled.`); }
    finally { setPending(false); }
  }

  async function signIn() {
    if (shiftPending || !contextReady) return;
    setShiftPending(true); setError(null); setShiftRetryable(false);
    try { setLease(await takeOperatorLease(stationToken)); }
    catch (failure) {
      setShiftRetryable(Boolean(kioskConnectionError(failure)));
      setError(kioskOperationError(failure, t`Sign in to the staff console with an account allowed to work this Station.`));
    }
    finally { setShiftPending(false); }
  }

  const unsaved = expiredQueue ? <div className="grid gap-5">
    {/* In-memory only: a kept photo goes to the online photo step, never to the device's disk (persona-fx-lending-r2 F2). */}
    <KioskUnsavedHandovers queue={expiredQueue} onDiscard={() => offline.discard(expiredQueue.scope)}
      onUsePhoto={activeSession && activeLease && offline.online && activeSession.station.kind === "handover" ? setKeptPhoto : undefined} />
    {activeSession && activeLease && offline.online && activeSession.station.kind === "handover"
      ? <KioskOnlineHandover token={stationToken} lease={activeLease} makerspaceId={activeSession.makerspace.id} initialPhoto={keptPhoto} />
      : <LiveStatus>{t`Reconnect and start an operator shift to record them online.`}</LiveStatus>}
  </div> : null;
  const workPanel = !contextReady ? null : recoveryId && activeSession ? <KioskReplayCorrection key={`${stationToken}/${recoveryId}`} id={recoveryId} token={stationToken} session={activeSession} online={offline.online} onQueueChange={offline.setQueue} />
    : unsaved ?? (queueMode && offline.queue ? <KioskOfflineHandover queue={offline.queue}
      onChange={() => { void offline.refresh(); }} retry={() => { void offline.retry(); }}
      acknowledge={() => { void lock().catch(() => setError(t`Local reset failed.`)); }} />
    : activeSession && activeLease ? <div className="grid gap-5">
      {!offline.queue && offline.keptQueues.length ? <KeptHandoverLists queues={offline.keptQueues} onPick={offline.select} /> : null}
      {activeSession.station.kind === "handover" && offline.online && !hasCommands ? <KioskOnlineHandover token={stationToken} lease={activeLease} makerspaceId={activeSession.makerspace.id}
        onWorkLoaded={work => offline.save(activeSession, activeLease, work)} /> : null}
      {!offline.online ? <LiveStatus>{t`Reconnect to unlock and load this handover`}</LiveStatus> : null}
      {offline.queue ? <button type="button" className="desk-button" onClick={() => setContinuing(true)}>{t`Continue with the handovers saved on this device`}</button> : null}
    </div> : null);
  return <KioskLayout context={{ title: activeSession?.station.name ?? t`Enter the station PIN`,
    subtitle: activeSession
      ? (activeSession.station.kind === "handover" ? t`${ph({ makerspaceName: activeSession.makerspace.name })} · handover station` : t`${ph({ makerspaceName: activeSession.makerspace.name })} · scanner station`)
      : t`Enter the station PIN to begin a handover.` }}
    connection={{ online: offline.online, queued: offline.queue?.commands.filter(command => command.status !== "succeeded").length }}
    idleCountdown={idle.seconds !== null && !hasCommands ? { seconds: idle.seconds, onKeep: idle.onKeep } : undefined}
    state={activeSession && !activeLease && !recoveryId && error ? { status: "error", error, onRetry: shiftRetryable ? () => { void signIn(); } : undefined } : { status: "ready" }}
    mode={!activeSession && offline.online ? "lock" : activeSession && !activeLease && !recoveryId ? "ready" : "work"}
    lock={{ title: t`Enter the station PIN`, helper: t`Ask a manager for the 8-digit PIN. It unlocks this device only.`,
      pending, error: error ?? undefined, submitLabel: t`Unlock station`, pendingLabel: t`Unlocking…`, onSubmit: pin => { void unlock(pin); } }}
    ready={{ primary: { label: t`Start operator shift`, pending: shiftPending, pendingLabel: t`Starting…`, onClick: () => { void signIn(); }, disabled: !offline.online || !contextReady,
      disabledReason: !offline.online ? t`Reconnect before starting an operator shift.` : !contextReady ? t`Preparing the tenant staff workspace.` : undefined } }}
    headerActions={activeSession ? [{ label: t`Full screen`, onClick: () => { void enterKioskMode(); } },
      { label: t`Lock station`, onClick: () => { if (lockNeedsConfirm) setResetRequested(true); else void lock().catch(() => setError(t`Local reset failed.`)); } }] : []}
    work={{ capture: !activeSession ? <Callout size="panel" tone="warn" lead={t`Reconnect to unlock and load this handover`} /> : offline.online && activeLease && !hasCommands && !queueMode && !recoveryId ? <KioskOnlineScanner token={stationToken} lease={activeLease} /> : <div className="rounded-xl border border-dashed border-outline p-8"><p className="title-panel">{offline.online ? t`Your handover workspace` : t`Keep working offline`}</p><p className="mt-3 text-muted">{t`Loaded handovers stay encrypted on this device until the server confirms them.`}</p></div>,
      panel: <div className="grid gap-5">{!activeSession && keptCount ? <UnsavedHandoversNotice count={keptCount} /> : null}
        {!activeSession ? <p className="text-muted">{t`The station PIN unlocks this device. An operator must then sign in before handling hardware.`}</p> : workPanel}{activeSession && error ? <Callout size="inline" tone="danger" lead={error} /> : null}
        {offline.storageError ? <LiveStatus className="text-muted">{offline.storageError}</LiveStatus> : null}</div> }}
    confirmLock={resetRequested ? { pendingCount: offline.pendingOnDevice || (offline.queue?.commands.length ?? 0), title: t`Discard handovers and lock?`,
      consequence: t`Queued handovers and their photos will be permanently removed from this device before they reach the server.`,
      onDiscard: () => { void lock(true).catch(() => setError(t`Local reset failed.`)); }, onKeep: () => setResetRequested(false) } : undefined} />;
}
