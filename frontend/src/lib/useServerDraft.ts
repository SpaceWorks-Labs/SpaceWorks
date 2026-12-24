import { useCallback, useState } from "react";

import { draftAfterSave, isRecord, keepTyped } from "./keepTyped";
import { useUnsavedWork } from "./unsavedWork";

/** `base` is what the server said at the last edit: a field that still holds it was not typed, so it follows the server. */
type Typed<T> = { value: T; base: T };
const shown = <T,>(typed: Typed<T> | null, server: T): T => !typed ? server
  : isRecord(typed.value) && isRecord(typed.base) && isRecord(server) ? keepTyped<object>(typed.value, typed.base, server) as T : typed.value;

/**
 * A form's draft over data the server owns (screens-04 F8, F9).
 *
 * Until something is typed the form shows the server's values and follows every refetch. From the first edit on
 * it keeps what was typed, so a refetch started by a neighbouring setting never replaces it; in an object the other
 * fields still take new values, so a save never puts back what a colleague changed (screens-02b-r2 F3). Only top-level
 * fields are compared: a list or a nested object counts as one field, so give each value its own key where two people
 * may edit different parts (screens-02b-r3 F2). `reset()` (on
 * Discard) lets it follow the server again. After a save call `saved(sent, answer)` with the draft that was sent: text typed
 * while the save ran stays, and the other fields take the server's answer (screens-04 L3). Do not copy server data
 * into state with an effect or a `key` on `updated_at`: both throw away unsaved input. A draft that was typed in is
 * registered with the leave guard.
 */
export function useServerDraft<T>(server: T) {
  const [typed, setTyped] = useState<Typed<T> | null>(null);
  const value = shown(typed, server);
  useUnsavedWork(typed !== null && JSON.stringify(value) !== JSON.stringify(server));
  const set = useCallback((next: T | ((current: T) => T)) => setTyped(current => ({
    value: typeof next === "function" ? (next as (current: T) => T)(shown(current, server)) : next, base: server,
  })), [server]);
  const reset = useCallback(() => setTyped(null), []);
  const saved = useCallback((sent: T, answer?: T) => setTyped(current => {
    const next = current && draftAfterSave(shown(current, server), sent, answer);
    return next === null ? null : { value: next, base: answer ?? sent };
  }), [server]);
  return { value, set, reset, saved, edited: typed !== null };
}
