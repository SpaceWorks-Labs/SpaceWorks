import { useEffect, useSyncExternalStore } from "react";
import { useLocation, useNavigate } from "react-router-dom";

import { readSession, removeSession, writeSession } from "../../../lib/safeStorage";

const KEY = "spaceworks.guardian-link";
const PREFIX = "#guardian=";
let held: string | null = null; // storage is blocked: at least this page keeps it
const listeners = new Set<() => void>();
const subscribe = (tell: () => void) => { listeners.add(tell); return () => { listeners.delete(tell); }; };

/** The e-mailed link this tab was opened with, kept until it is used, also across a sign-in that leaves the page. */
export const pendingGuardianLink = () => readSession(KEY) ?? held;
export function forgetGuardianLink() { held = null; removeSession(KEY); listeners.forEach(tell => tell()); }
/** The card may be on screen before the address bar has been read, so it follows the link instead of reading it once. */
export const usePendingGuardianLink = () => useSyncExternalStore(subscribe, pendingGuardianLink);

/** Take the single-use token out of the address bar before anything else can read or share it. */
export function useGuardianLinkArrival() {
  const { hash, pathname, search } = useLocation();
  const navigate = useNavigate();
  useEffect(() => {
    if (!hash.startsWith(PREFIX)) return;
    let token = "";
    try { token = decodeURIComponent(hash.slice(PREFIX.length)); } catch { /* a cut link is refused by the server */ }
    if (token) { held = token; writeSession(KEY, token); listeners.forEach(tell => tell()); }
    void navigate(pathname + search, { replace: true });
  }, [hash, pathname, search, navigate]);
}
