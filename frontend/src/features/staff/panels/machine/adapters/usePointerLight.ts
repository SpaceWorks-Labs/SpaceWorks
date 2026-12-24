import { useEffect, useRef } from "react";

import { isRetryable } from "../../../../../lib/api/errors";
import { warnStopFailed } from "./stopWarning";

/** A command waits this long for the bridge before the server drops it (`COMMAND_TTL_SECONDS`), and only then does the light start. */
const COMMAND_WAIT_SECONDS = 120;
/** Sends the stop. `keepalive` lets it outlive a page that is being closed. */
export type LightOff = (keepalive?: boolean) => Promise<unknown>;
type Light = { off: LightOff; until: number };

/**
 * A light that a screen switched on (screens-02b L3 and r3 F4).
 *
 * Leaving the screen, by tab, page, dialog or closing the browser, sends the stop. If that stop fails, the warning
 * stays on the next screen. A stop always wins from a light request that is still on its way. A change of `target`
 * counts as leaving. The server's own time limit stays the last protection.
 */
export function usePointerLight(target = "") {
  const light = useRef<Light | null>(null);
  const sending = useRef<Promise<unknown> | null>(null);
  const turns = useRef(0);

  /** `seconds`: how long the light may stay on. Leave it out when the command has no time limit. */
  const turnOn = async <T,>(request: () => Promise<T>, off: LightOff, seconds = Infinity): Promise<T> => {
    const before = light.current;
    const mine: Light = { off, until: Date.now() + (seconds + COMMAND_WAIT_SECONDS) * 1000 };
    light.current = mine;
    turns.current += 1;
    const job = request();
    sending.current = job;
    try { return await job; } catch (error) {
      // A refusal switched nothing on; after a lost connection the command may still have arrived.
      if (!isRetryable(error) && light.current === mine) light.current = before;
      throw error;
    } finally { if (sending.current === job) sending.current = null; }
  };

  const turnOff = async (off: LightOff) => {
    const turn = turns.current;
    const running = sending.current;
    const first = off();
    if (running) {
      // The stop may overtake the light, so it is sent again once the light request has ended.
      await Promise.allSettled([first, running]);
      await off();
    } else await first;
    if (turns.current === turn) light.current = null;
  };

  useEffect(() => {
    const isOn = () => light.current !== null && Date.now() < light.current.until;
    const closing = () => { if (isOn()) light.current!.off(true).catch(() => undefined); };
    window.addEventListener("pagehide", closing);
    return () => {
      window.removeEventListener("pagehide", closing);
      if (!isOn()) return;
      const { off } = light.current!;
      turnOff(off).catch(() => { if (light.current) warnStopFailed("pointer", off); });
    };
  }, [target]); // eslint-disable-line react-hooks/exhaustive-deps -- turnOff only reads refs

  return { turnOn, turnOff };
}
