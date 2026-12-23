import { useCallback, useState } from "react";

/**
 * A form's draft over data the server owns (screens-04 F8, F9).
 *
 * Until something is typed the form shows the server's values and follows every refetch. From the first edit on
 * it keeps what was typed, so a refetch started by a neighbouring setting never replaces it. `reset()` (after a
 * save, or on Discard) lets it follow the server again. Do not copy server data into state with an effect or a
 * `key` on `updated_at`: both throw away unsaved input.
 */
export function useServerDraft<T>(server: T) {
  const [typed, setTyped] = useState<{ value: T } | null>(null);
  const value = typed ? typed.value : server;
  const set = useCallback((next: T | ((current: T) => T)) => setTyped(current => ({
    value: typeof next === "function" ? (next as (current: T) => T)(current ? current.value : server) : next,
  })), [server]);
  const reset = useCallback(() => setTyped(null), []);
  return { value, set, reset, edited: typed !== null };
}
