import { useEffect, useEffectEvent, useMemo, useRef } from "react";
import { nextNamesDeadline, type OfflineCheckInState } from "./eventCheckInOfflineStore";

const CHECK_MS = 60_000;
const hasPassed = (time: string | null) => time !== null && Date.parse(time) <= Date.now();

/**
 * Offline check-in: a page left open past the end of its attendee list, a refused guest's deadline or the server's lets
 * the names go that go then. A timer alone counts elapsed time, which is wrong after the device slept or its clock was
 * set, so the deadline is also compared with the clock once a minute (P1 F14); nothing runs while it lies ahead.
 * `onDue` answers whether the names went: if not, the next check tries again. It also runs when the page becomes
 * visible, as another tab may have changed the stored check-ins.
 */
export function useNamesDeadline(state: OfflineCheckInState | null, onDue: () => Promise<boolean>) {
  const deadline = useMemo(() => state && nextNamesDeadline(state), [state]);
  /** What has to be cleaned up next. A passed one stays until that is done, also when the state is replaced meanwhile. */
  const pending = useRef<string | null>(null);
  const running = useRef(false);
  const run = useEffectEvent(async () => {
    if (running.current) return;
    running.current = true;
    const late = hasPassed(pending.current) ? pending.current : null;
    if (late) pending.current = null;
    try { if (!await onDue() && late) pending.current = late; } finally { running.current = false; }
  });
  useEffect(() => {
    if (!hasPassed(pending.current)) pending.current = deadline;
    if (!deadline) return;
    const timer = window.setTimeout(() => { if (hasPassed(pending.current)) void run(); },
      Math.min(Math.max(Date.parse(deadline) - Date.now() + 1000, 0), 2 ** 31 - 1));
    return () => window.clearTimeout(timer);
  }, [state, deadline]);
  useEffect(() => {
    const check = window.setInterval(() => { if (hasPassed(pending.current)) void run(); }, CHECK_MS);
    const visibility = () => { if (!document.hidden) void run(); };
    document.addEventListener("visibilitychange", visibility);
    return () => { window.clearInterval(check); document.removeEventListener("visibilitychange", visibility); };
  }, []);
}
