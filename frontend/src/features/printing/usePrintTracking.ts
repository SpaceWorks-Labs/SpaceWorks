import { useEffect, useRef, useState } from "react";

import { StructuredApiError, isSurfaceOff } from "../../lib/api/errors";
import { readStorage, removeStorage, writeStorage } from "../../lib/safeStorage"; // blocked site data must not crash the page (UIUX-AUDIT-1.0.0 UX-A)
import { publicDeskPath } from "../kiosk/publicDesk";

/**
 * The print this browser follows (screens-09 F10). It comes from the private link or from the last visit, and goes
 * when the person stops tracking it or the server no longer knows it. A shared desk never remembers one: the next
 * person must not open, or cancel, somebody else's job.
 */
export function usePrintTracking(makerspaceSlug: string) {
  const [token, setToken] = useState("");
  const shared = Boolean(publicDeskPath());
  const key = makerspaceSlug ? `tinkerspace.printStatus.${makerspaceSlug}` : "";
  const linkHandled = useRef(false);
  useEffect(() => {
    if (linkHandled.current) return;
    linkHandled.current = true;
    const linked = new URLSearchParams(window.location.search).get("token")?.trim();
    const stored = key && !shared ? readStorage(key).trim() : "";
    if (linked || stored) setToken(linked || stored);
  }, [key, shared]);
  useEffect(() => { if (key && token && !shared) writeStorage(key, token); }, [token, key, shared]);
  function stop() {
    if (key) removeStorage(key);
    setToken("");
    const url = new URL(window.location.href);
    if (!url.searchParams.has("token")) return;
    url.searchParams.delete("token");
    window.history.replaceState(window.history.state, "", url.pathname + url.search + url.hash);
  }
  return { token, track: setToken, stop, shared, storageKey: key };
}

/** A job the server no longer knows is not remembered for the next visit; a switched-off module may come back. */
export function useForgetMissingPrint(storageKey: string, error: unknown) {
  const missing = error instanceof StructuredApiError && error.status === 404 && !isSurfaceOff(error);
  useEffect(() => { if (missing && storageKey) removeStorage(storageKey); }, [missing, storageKey]);
}
