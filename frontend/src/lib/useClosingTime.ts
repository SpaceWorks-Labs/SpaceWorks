import { useEffect, useRef } from "react";

/** Calls `onClose` when the closing time comes (at once when it has passed). */
export function useClosingTime(closesAt: string | null | undefined, active: boolean, onClose: () => void) {
  const latest = useRef(onClose);
  useEffect(() => { latest.current = onClose; });
  useEffect(() => {
    const at = closesAt ? Date.parse(closesAt) : NaN;
    if (!active || !Number.isFinite(at)) return;
    // Browsers store a timer delay as a signed 32-bit number (about 24.8 days); a longer one fires at once and
    // would wipe the drafts of a round that has not closed. Wait in capped slices until the close time.
    let timeout = 0;
    const arm = () => {
      timeout = window.setTimeout(() => { if (at > Date.now()) arm(); else latest.current(); },
        Math.min(Math.max(0, at - Date.now()), 2_147_483_647));
    };
    arm();
    return () => window.clearTimeout(timeout);
  }, [closesAt, active]);
}
