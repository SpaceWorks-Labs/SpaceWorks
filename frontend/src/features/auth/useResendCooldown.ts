import { useCallback, useEffect, useState } from "react";

/** A countdown that `restart()` sets to `seconds`; `left` is 0 once the resend control may unlock. */
export function useResendCooldown(seconds: number) {
  const [left, setLeft] = useState(0);
  useEffect(() => {
    if (left <= 0) return;
    const timer = window.setTimeout(() => setLeft(value => value - 1), 1000);
    return () => window.clearTimeout(timer);
  }, [left]);
  const restart = useCallback(() => setLeft(seconds), [seconds]);
  return { left, restart };
}
