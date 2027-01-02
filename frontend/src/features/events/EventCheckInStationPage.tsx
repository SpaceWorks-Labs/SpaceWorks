import { ph, plural, t } from "@lingui/core/macro";
import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";

import { KioskLayout } from "../../components/layouts";
import { useStationConnection } from "../kiosk/useStationConnection";
import { isSignedOut, signedOutText, stationRefusal } from "./stationRefusals";
import {
  downloadStationRoster,
  fetchStationBadge,
  endStationSession,
  resumeStationSession,
  startStationSession,
  syncStationRoster,
} from "../staff/eventCheckInOfflineApi";
import { hasLeftovers, type OfflineCheckInState } from "../staff/eventCheckInOfflineRecords";
import { loadOfflineState, startNewStationSignIn, wipeOfflineState } from "../staff/eventCheckInOfflineStore";
import { OfflineCheckInOperator } from "../staff/OfflineCheckInOperator";

export function EventCheckInStationPage() {
  const { stationToken = "" } = useParams();
  return <Station key={stationToken} stationToken={stationToken} />;
}

/** Each kind of record that locking removes, as its own sentence. */
function lostByLocking({ operations, badgeReceipts = [], conflicts = [], lost = [] }: OfflineCheckInState) {
  return [
    operations.length ? plural(ph({ pendingCount: operations.length }), {
      one: "# unsynced check-in will be permanently removed from this device before it reaches the server.",
      other: "# unsynced check-ins will be permanently removed from this device before they reach the server.",
    }) : "",
    badgeReceipts.length ? plural(ph({ badgePrints: badgeReceipts.length }), {
      one: "# badge print will be removed before the server knows that the badge was printed.",
      other: "# badge prints will be removed before the server knows that the badges were printed.",
    }) : "",
    conflicts.length ? plural(ph({ refusedCheckIns: conflicts.length }), {
      one: "# check-in that the server refused has not been noted yet.",
      other: "# check-ins that the server refused have not been noted yet.",
    }) : "",
    lost.length ? plural(ph({ guestsToCheckInAgain: lost.length }), {
      one: "# record of a guest to check in again has not been ticked off yet.",
      other: "# records of guests to check in again have not been ticked off yet.",
    }) : "",
  ].filter(Boolean).join(" ");
}

function Station({ stationToken }: { stationToken: string }) {
  const scope = `station:${stationToken}`;
  const lockKey = `${scope}:lock-pending`;
  const online = useStationConnection();
  const [active, setActive] = useState(false);
  const [leftover, setLeftover] = useState<OfflineCheckInState | null>(null);
  const [pending, setPending] = useState(false);
  const [revocationPending, setRevocationPending] = useState(() => {
    try { return sessionStorage.getItem(lockKey) === "1"; } catch { return false; }
  });
  const [restoring, setRestoring] = useState(!revocationPending);
  const [restoreFailed, setRestoreFailed] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!restoring || !online) return;
    let live = true;
    void resumeStationSession(stationToken).then(() => {
      if (live) setActive(true);
    }).catch((failure: unknown) => {
      if (live && !isSignedOut(failure)) {
        setRestoreFailed(true);
        setError(t`Couldn’t check the existing station session. Retry or enter the station PIN.`);
      }
    }).finally(() => {
      if (live) setRestoring(false);
    });
    return () => { live = false; };
  }, [online, restoring, stationToken]);

  async function submit(pin: string) {
    setPending(true);
    setError(null);
    try {
      await startStationSession(stationToken, pin);
      // Full or unreadable storage never keeps the station locked; the list itself says so once it is open.
      await startNewStationSignIn(scope).catch(() => undefined);
      setRestoreFailed(false);
      setActive(true);
    }
    catch (failure) {
      setError(stationRefusal(failure, "unlock"));
    }
    finally { setPending(false); }
  }

  /** A refused request may mean that this station was signed out: then the PIN is asked for again, with the reason. */
  async function whileSignedIn<T>(work: Promise<T>) {
    try { return await work; } catch (failure) {
      if (isSignedOut(failure) && await resumeStationSession(stationToken).then(() => false, isSignedOut)) {
        const kept = await loadOfflineState(scope).catch(() => null);
        setError(signedOutText(kept?.operations.length ?? 0));
        setActive(false);
      }
      throw failure;
    }
  }

  async function revoke() {
    setPending(true);
    setError(null);
    try {
      await endStationSession(stationToken);
      try { sessionStorage.removeItem(lockKey); } catch { /* browser storage unavailable */ }
      setActive(false);
      setRevocationPending(false);
    } catch {
      setError(t`The server did not confirm the station lock. Retry to end this session.`);
    } finally {
      setPending(false);
    }
  }

  async function exit() {
    try {
      await wipeOfflineState(scope);
    } catch {
      setLeftover(null);
      setError(t`Couldn't wipe local check-ins. Keep this station open and try again.`);
      return;
    }
    setLeftover(null);
    // Only the pending lock intent survives reload here. Authority stays in the HttpOnly cookie.
    try { sessionStorage.setItem(lockKey, "1"); } catch { /* browser storage unavailable */ }
    setRevocationPending(true);
    await revoke();
  }

  async function requestExit() {
    try {
      const stored = await loadOfflineState(scope);
      if (hasLeftovers(stored)) setLeftover(stored);
      else await exit();
    } catch { setError(t`Couldn't read local check-ins. Keep this station open and try again.`); }
  }

  return <KioskLayout context={{ title: active ? t`Event check-in station` : t`Enter the station PIN`, subtitle: t`Door check-in · Station` }}
    connection={{ online }} state={{ status: "ready" }} mode={active && !revocationPending ? "work" : "lock"}
    lock={{ title: t`Enter the station PIN`, helper: t`Ask an organiser for the 8-digit PIN. It unlocks check-in on this device only.`,
      pending: pending || (restoring && online), error: error ?? undefined, disabledReason: revocationPending ? t`Finish locking this station before unlocking it again.` : !online ? t`Reconnect to unlock this station.` : undefined,
      submitLabel: t`Unlock station`, pendingLabel: restoring ? t`Checking station session…` : t`Unlocking…`, onSubmit: pin => { void submit(pin); } }}
    headerActions={revocationPending ? [{ label: t`Retry station lock`, pending, pendingLabel: t`Locking…`, onClick: () => { void revoke(); } }]
      : active ? [{ label: t`Lock station`, onClick: () => { void requestExit(); } }]
      : restoreFailed && online ? [{ label: t`Retry station session`, disabled: pending, onClick: () => {
        setError(null); setRestoreFailed(false); setRestoring(true);
      } }] : []}
    confirmLock={leftover ? { title: t`Discard check-ins and lock?`, consequence: lostByLocking(leftover), onDiscard: () => { void exit(); }, onKeep: () => setLeftover(null) } : undefined}
    work={{ capture: <OfflineCheckInOperator scope={scope} autoDownload fetchBadge={(registrationId) => fetchStationBadge(stationToken, registrationId)} explain={stationRefusal} download={() => whileSignedIn(downloadStationRoster(stationToken))} synchronize={(roster, operations, receipts) => whileSignedIn(syncStationRoster(stationToken, roster, operations, receipts))} />,
      panel: <div className="rounded-xl border border-line bg-panel p-6"><h2 className="title-panel">{t`Welcome them in`}</h2>{active && !revocationPending && error ? <p role="alert" className="mt-3 text-danger">{error}</p> : null}<p className="mt-3 text-muted">{t`Scan a guest's ticket or type its code. Check-ins saved on this device sync when you reconnect.`}</p></div> }} />;
}
