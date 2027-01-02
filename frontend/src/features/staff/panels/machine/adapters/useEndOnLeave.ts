import { useEffect, useRef } from "react";

import { stopBeforeSignOut } from "../../../../../lib/stopsBeforeSignOut";
import type { Watch } from "./adaptersApi";

/**
 * Ends an open camera watch when its screen is left: another tab or page, signing out, closing the browser
 * (screens-02b-r4 F7). A camera and a microphone must not go on for nobody; the five-minute limit is the last
 * protection. Returns whether the screen was left, for a watch that opens only after that.
 */
export function useEndOnLeave(watch: Watch | null, end: (id: string, keepalive?: boolean) => Promise<unknown>) {
  const latest = useRef({ watch, end });
  latest.current = { watch, end };
  const left = useRef(false);
  useEffect(() => {
    left.current = false;
    const leave = (keepalive = false) => {
      const { watch: open, end: send } = latest.current;
      if (!open || open.ended_at || new Date(open.expires_at).getTime() <= Date.now()) return undefined;
      return send(open.id, keepalive).catch(() => undefined);
    };
    const closing = () => { void leave(true); };
    window.addEventListener("pagehide", closing);
    const forget = stopBeforeSignOut(() => leave());
    return () => { left.current = true; window.removeEventListener("pagehide", closing); forget(); void leave(); };
  }, []);
  return left;
}
