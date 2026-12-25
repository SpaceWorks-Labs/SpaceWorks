import { useEffect, useRef } from "react";

import { isRetryable } from "../../../../../lib/api/errors";
import { stopBeforeSignOut } from "../../../../../lib/stopsBeforeSignOut";
import { stopLast } from "./stopLast";
import { followStop, warnStopFailed } from "./stopWarning";

/** A command waits this long for the bridge before the server drops it, and only then does the light start: "Show on shelf"
 *  (`services_shelf_pointer.COMMAND_TTL_SECONDS`), and a command sent to one target (`services_adapter_commands`). */
const SHELF_WAIT_SECONDS = 120;
export const COMMAND_WAIT_SECONDS = 600;
/** Sends the stop. `keepalive` lets it outlive a page that is being closed. */
export type LightOff = (keepalive?: boolean) => Promise<unknown>;
type Light = { off: LightOff; until: number };

/**
 * The lights that a screen switched on (screens-02b L3, r3 F4, r4 F4 and F6).
 *
 * Leaving the screen, by tab, page, dialog, sign-out or closing the browser, sends the stop. If that stop fails, the
 * warning stays on the next screen. A stop always wins from the light requests that are still on their way. A change of
 * `target` counts as leaving; `name` says in the warning which pointer it is, and
 * with `adapterId` the bridge's own answer to that stop is followed too. The server's own time limit stays the
 * last protection.
 */
export function usePointerLight(target = "", name = "", adapterId = "") {
  /** Every light that may be on, oldest first. */
  const lights = useRef<Light[]>([]);
  const starting = useRef(new Set<Promise<unknown>>());
  const turns = useRef(0);

  /** `seconds`: how long the light may stay on, after at most `wait` seconds in the queue. */
  const turnOn = async <T,>(request: () => Promise<T>, off: LightOff, seconds: number, wait = SHELF_WAIT_SECONDS): Promise<T> => {
    const mine: Light = { off, until: Date.now() + (seconds + wait) * 1000 };
    lights.current = [...lights.current.filter(light => Date.now() < light.until), mine];
    turns.current += 1;
    const job = request();
    starting.current.add(job);
    try { return await job; } catch (error) {
      // A refusal switched nothing on; after a lost connection the command may still have arrived.
      if (!isRetryable(error)) lights.current = lights.current.filter(light => light !== mine);
      throw error;
    } finally { starting.current.delete(job); }
  };

  const turnOff = async <T,>(off: (keepalive?: boolean) => Promise<T>): Promise<Awaited<T>> => {
    const turn = turns.current;
    const unchanged = () => turns.current === turn;
    const row = await stopLast(off, starting.current, unchanged, () => warnStopFailed("pointer", { key: target, name, adapterId, retry: off }));
    if (unchanged()) lights.current = [];
    return row;
  };

  useEffect(() => {
    const lastLit = () => lights.current.filter(light => Date.now() < light.until).at(-1);
    const stop = () => {
      const lit = lastLit();
      return lit && turnOff(lit.off).then(row => followStop("pointer", { key: target, name, adapterId, retry: lit.off }, row),
        (error: unknown) => { if (lights.current.length) warnStopFailed("pointer", { key: target, name, adapterId, retry: lit.off, error }); });
    };
    const closing = () => { lastLit()?.off(true).catch(() => undefined); };
    window.addEventListener("pagehide", closing);
    const forget = stopBeforeSignOut(stop);
    return () => {
      window.removeEventListener("pagehide", closing);
      forget();
      void stop();
    };
  }, [target]); // eslint-disable-line react-hooks/exhaustive-deps -- turnOff only reads refs; the name belongs to the target

  return { turnOn, turnOff };
}
