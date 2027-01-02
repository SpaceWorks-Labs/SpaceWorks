import { useEffect, useRef, useState } from "react";

import type { AdapterCommand } from "./adaptersApi";
import { commandEnd, type CommandEnd } from "./followCommand";
import { warnStopFailed } from "./stopWarning";

/** `end`: the request arrived, but the bridge did not do it. `error`: the request itself failed. */
export type StopState = { state: "" | "sent" | "stopped" | "failed"; end?: CommandEnd; error?: unknown };
const NONE: StopState = { state: "" };

/**
 * Follows a stop until the bridge confirms it, for a pointer and for a machine (screens-02b-r5 F3). "sent" is all that
 * is known before that. When the screen was left, a stop that never arrived is still said, on the next screen.
 */
export function useStopCheck(what: "pointer" | "machine", adapterId: string, key: string, name: string) {
  const [check, setCheck] = useState<StopState>(NONE);
  const turn = useRef(0);
  /** Something new was pressed after the stop, but did not get through yet. */
  const newer = useRef(false);
  const left = useRef(false);
  const failed = useRef<(() => void) | null>(null);
  useEffect(() => { left.current = false; return () => { left.current = true; failed.current?.(); }; }, []);

  /** Something new got through: nothing of the earlier stop is worth saying. */
  const reset = () => { turn.current += 1; newer.current = false; failed.current = null; setCheck(NONE); };
  /** Something new was pressed. A stop that is not confirmed is followed until that gets through. */
  const moveOn = () => { newer.current = true; if (check.state === "stopped") setCheck(NONE); };
  const fail = (why: Pick<StopState, "end" | "error">, retry: () => Promise<unknown>) => {
    const warn = () => warnStopFailed(what, { key, name, adapterId, retry, error: why.error });
    if (left.current) { warn(); return; }
    failed.current = warn;
    setCheck({ state: "failed", ...why });
  };
  /** `stopped` runs once the bridge confirmed it, unless something newer was pressed. */
  const follow = (row: AdapterCommand, retry: () => Promise<unknown>, stopped?: () => void) => {
    reset();
    const mine = turn.current;
    setCheck({ state: "sent" });
    void commandEnd(adapterId, row, () => turn.current === mine).then(end => {
      if (!end) return;
      if (end.status !== "succeeded") { fail({ end }, retry); return; }
      if (left.current) return;
      setCheck(newer.current ? NONE : { state: "stopped" });
      if (!newer.current) stopped?.();
    });
  };
  return { ...check, follow, fail, moveOn, reset };
}
