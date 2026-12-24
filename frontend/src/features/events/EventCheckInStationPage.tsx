import { plural, t } from "@lingui/core/macro";
import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";

import { KioskLayout } from "../../components/layouts";
import { StructuredApiError } from "../../lib/api/errors";
import { useStationConnection } from "../kiosk/useStationConnection";
import {
  downloadStationRoster,
  fetchStationBadge,
  endStationSession,
  resumeStationSession,
  startStationSession,
  syncStationRoster,
} from "../staff/eventCheckInOfflineApi";
import { loadOfflineState, wipeOfflineState } from "../staff/eventCheckInOfflineStore";
import { OfflineCheckInOperator } from "../staff/OfflineCheckInOperator";

/** A refusal that names no reason of its own: the server hides on purpose whether PIN, link or time was wrong. */
const plainRefusal = (failure: StructuredApiError) => [401, 403, 404].includes(failure.status)
  && [undefined, "permission_denied", "not_authenticated", "authentication_failed", "not_found"].includes(failure.code);

export function EventCheckInStationPage() {
  const { stationToken = "" } = useParams();
  return <Station key={stationToken} stationToken={stationToken} />;
}

function Station({ stationToken }: { stationToken: string }) {
  const scope = `station:${stationToken}`;
  const lockKey = `${scope}:lock-pending`;
  const online = useStationConnection();
  const [active, setActive] = useState(false);
  const [pendingCount, setPendingCount] = useState<number | null>(null);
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
      if (live && !(failure instanceof StructuredApiError && [401, 403, 404].includes(failure.status))) {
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
      setRestoreFailed(false);
      setActive(true);
    }
    catch (failure) {
      if (failure instanceof TypeError) setError(t`Can't reach the server. Check the connection and try again.`);
      else if (failure instanceof StructuredApiError && failure.status === 429) setError(t`Too many attempts. Wait a minute and try again.`);
      else if (failure instanceof StructuredApiError && failure.status >= 500) setError(t`The station is temporarily unavailable. Try again in a moment.`);
      else if (failure instanceof StructuredApiError && plainRefusal(failure)) setError(t`That PIN did not unlock this station. Check it with an organiser. A station also opens only around its event's check-in times.`);
      else if (failure instanceof StructuredApiError && failure.code) setError(failure.detail ?? failure.message);
      else setError(t`Couldn’t unlock the station. Try again.`);
    }
    finally { setPending(false); }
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
      setPendingCount(null);
      setError(t`Couldn't wipe local check-ins. Keep this station open and try again.`);
      return;
    }
    setPendingCount(null);
    // Only the pending lock intent survives reload here. Authority stays in the HttpOnly cookie.
    try { sessionStorage.setItem(lockKey, "1"); } catch { /* browser storage unavailable */ }
    setRevocationPending(true);
    await revoke();
  }

  async function requestExit() {
    try {
      const stored = await loadOfflineState(scope);
      if (stored?.operations.length) setPendingCount(stored.operations.length);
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
    confirmLock={pendingCount !== null ? { pendingCount, title: t`Discard check-ins and lock?`,
      consequence: plural(pendingCount, {
        one: "# unsynced check-in will be permanently removed from this device before it reaches the server.",
        other: "# unsynced check-ins will be permanently removed from this device before they reach the server.",
      }), onDiscard: () => { void exit(); }, onKeep: () => setPendingCount(null) } : undefined}
    work={{ capture: <OfflineCheckInOperator scope={scope} autoDownload fetchBadge={(registrationId) => fetchStationBadge(stationToken, registrationId)} download={() => downloadStationRoster(stationToken)} synchronize={(roster, operations, receipts) => syncStationRoster(stationToken, roster, operations, receipts)} />,
      panel: <div className="rounded-xl border border-line bg-panel p-6"><h2 className="title-panel">{t`Welcome them in`}</h2>{active && !revocationPending && error ? <p role="alert" className="mt-3 text-danger">{error}</p> : null}<p className="mt-3 text-muted">{t`Scan a guest's ticket or type its code. Check-ins saved on this device sync when you reconnect.`}</p></div> }} />;
}
