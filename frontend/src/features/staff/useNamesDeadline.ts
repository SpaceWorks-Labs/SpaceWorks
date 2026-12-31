import { useEffect, useEffectEvent } from "react";
import { nextNamesDeadline, type OfflineCheckInState } from "./eventCheckInOfflineStore";

/**
 * Offline check-in: a page left open past the end of its attendee list, a refused guest's deadline or the server's lets
 * the names go that go then. `onDue` also runs when the page becomes visible again, as another tab may have changed the
 * stored check-ins.
 */
export function useNamesDeadline(state: OfflineCheckInState | null, onDue: () => void) {
  const due = useEffectEvent(onDue);
  const deadline = state && nextNamesDeadline(state);
  useEffect(() => {
    if (!deadline) return;
    const timer = window.setTimeout(() => due(), Math.min(Math.max(Date.parse(deadline) - Date.now() + 1000, 0), 2 ** 31 - 1));
    return () => window.clearTimeout(timer);
  }, [deadline]);
  useEffect(() => {
    const visibility = () => { if (!document.hidden) due(); };
    document.addEventListener("visibilitychange", visibility);
    return () => document.removeEventListener("visibilitychange", visibility);
  }, []);
}
