import { t } from "@lingui/core/macro";
import { useCallback, useEffect, useRef, useState, useSyncExternalStore, type ReactNode } from "react";
import { useLocation } from "react-router-dom";
import { CenteredCardLayout } from "../../components/layouts";
import { clearAccessToken } from "../../lib/api/sessionTokens";
import { deskSignedOutSinceLoad, pendingDeskSignOut, subscribeDeskSignOut } from "../../lib/api/deskSignOut";
import { isStationPath, returnToDesk, signOutDesk } from "./publicDesk";

const RETRY_MS = 15_000;

/** While the last person's sign-out from a shared desk is not confirmed, no tab of this browser shows anything they or
 *  the next person could use; the sign-out is repeated until the server confirms it (decision 2243). */
export function DeskSignOutGate({ children }: { children: ReactNode }) {
  const pending = useSyncExternalStore(subscribeDeskSignOut, pendingDeskSignOut);
  // This page was loaded before somebody was signed out here, so it may still show them (screens-09-r3 F1).
  const outdated = useSyncExternalStore(subscribeDeskSignOut, deskSignedOutSinceLoad);
  // A staffed station has its own lock and may hold unsent handovers, so it is neither covered nor reloaded.
  const station = isStationPath(useLocation().pathname);
  const [trying, setTrying] = useState(true);
  const [failed, setFailed] = useState(false);
  // Stays set until the page reloads: the last person's loaded data must not flash up in between.
  const [locked, setLocked] = useState(false);
  const inFlight = useRef(false);
  const lastDesk = useRef(pending);
  const leaving = useRef(false);
  const attempt = useCallback(async () => {
    if (inFlight.current) return;
    inFlight.current = true; setTrying(true);
    const done = await signOutDesk();
    inFlight.current = false; setTrying(false); setFailed(!done);
  }, []);
  const waiting = pending !== null;
  useEffect(() => {
    if (!waiting) return undefined;
    // A second tab still holds the last person's access in memory.
    if (!station) void clearAccessToken("person");
    void attempt();
    const again = () => { void attempt(); };
    const timer = window.setInterval(again, RETRY_MS);
    window.addEventListener("online", again);
    return () => { window.clearInterval(timer); window.removeEventListener("online", again); };
  }, [waiting, station, attempt]);
  useEffect(() => {
    setLocked(!station && (pending !== null || lastDesk.current !== null));
    if (pending) { lastDesk.current = pending; return; }
    const desk = lastDesk.current ?? outdated;
    lastDesk.current = null;
    if (!desk || station || leaving.current) return;
    leaving.current = true;
    void clearAccessToken("person");
    returnToDesk(desk);
  }, [pending, station, outdated]);
  if (station || (!waiting && !locked && outdated === null)) return children;
  return <CenteredCardLayout media={{ icon: "Lock", tone: "warn" }} title={t`Signing out the last person`}
    body={!failed ? t`One moment. This shared screen opens again when it is done.`
      : <p role="alert">{t`This shared screen stays locked, because the last person's sign-out could not be confirmed. Check the connection. It tries again by itself and opens when the sign-out is confirmed.`}</p>}
    primary={{ label: t`Try again`, pending: trying, pendingLabel: t`Signing out…`, onClick: () => { void attempt(); } }} state={{ status: "ready" }} />;
}
