import { useCallback, useLayoutEffect, useRef, useState } from "react";

import { changedKeys, draftAfterSave, isRecord, type Groups } from "./keepTyped";
import { useUnsavedWork } from "./unsavedWork";

/**
 * `base` is what the server said at the last edit: a field that still holds it was not typed, so it follows the server.
 * `seen` is what the server said when each typed field was first typed: a later change there was made by someone else.
 */
type Typed<T> = { value: T; base: T; seen: T };
/** A finished save, shown until the server's data (`over`, as it was then) changes. `answered`: the server's own answer. */
type Settled<T> = { value: T; over: string; answered: boolean };

const json = (value: unknown) => JSON.stringify(value);
const differ = (left: unknown, right: unknown) => json(left) !== json(right);
type Fields = Record<string, unknown>;
type FieldGroups = Groups<Fields>;
const NO_GROUPS: FieldGroups = [];
/** The typed fields, each with the rest of its group; `null` for a draft that is one plain value or a list. */
const typedFields = <T,>({ value, base }: Typed<T>, server: T, groups: FieldGroups): string[] | null =>
  isRecord(value) && isRecord(base) && isRecord(server) ? [...changedKeys(value as Fields, base as Fields, groups)] as string[] : null;
/** `server`, with the typed fields taken from `kept`. */
const withTyped = <T,>(fields: string[], kept: T, server: T): T =>
  ({ ...server, ...Object.fromEntries(fields.map(key => [key, (kept as Fields)[key]])) });

const shown = <T,>(typed: Typed<T> | null, server: T, groups: FieldGroups): T => {
  if (!typed) return server;
  const fields = typedFields(typed, server, groups);
  return fields ? withTyped(fields, typed.value, server) : typed.value;
};

/** Fields typed earlier keep what was seen then; a field typed now was seen as the server has it now. */
const seenAt = <T,>(typed: Typed<T> | null, server: T, groups: FieldGroups): T => {
  if (!typed) return server;
  const fields = typedFields(typed, server, groups);
  if (fields && isRecord(typed.seen)) return withTyped(fields, typed.seen, server);
  return differ(typed.value, typed.base) ? typed.seen : server;
};

const conflicts = <T,>(typed: Typed<T>, server: T, groups: FieldGroups): boolean => {
  const { value, base, seen } = typed;
  const clash = (mine: unknown, before: unknown, now: unknown) => differ(before, now) && differ(mine, now);
  const fields = typedFields(typed, server, groups);
  return fields && isRecord(seen) ? fields.some(key => clash((value as Fields)[key], (seen as Fields)[key], (server as Fields)[key]))
    : differ(value, base) && clash(value, seen, server);
};

/**
 * A form's draft over data the server owns (screens-04 F8, F9).
 *
 * Until something is typed the form shows the server's values and follows every refetch. From the first edit on
 * it keeps what was typed, so a refetch started by a neighbouring setting never replaces it; in an object the other
 * fields still take new values, so a save never puts back what a colleague changed (screens-02b-r2 F3). Only top-level
 * fields are compared: a list or a nested object counts as one field, so give each value its own key where two people
 * may edit different parts (screens-02b-r3 F2). `reset()` (on
 * Discard) lets it follow the server again. After a save call `saved(sent, answer)` with the draft that was sent: text typed
 * while the save ran stays, and the other fields take the server's answer (screens-04 L3). Without an `answer` they keep what
 * was sent until the reload arrives, so a slow or failed reload never brings the old values back (screens-04-r3 F2).
 * `loaded` is what the server last gave, or this form's own save: send only what differs from it (`changedOnly`), so a page
 * that was open for long does not put back what a colleague changed.
 * `changedElsewhere`: someone else changed a field that is typed here; a form shows it before the save (screens-04-r3 F5).
 * `groups` names the fields that make one price or one rule together: when one is typed, the others stay as they were seen too,
 * and a change to any of them counts as `changedElsewhere`, so two people's halves are never mixed (screens-04-r4 F1).
 * A form that stays on screen while the record it edits changes (another template, machine or organization) needs a `key` made of
 * that record's id: without it a save that ends late puts the old record's text in the new one (screens-04-r4 F2).
 * Do not copy server data into state with an effect or a `key` on `updated_at`: both throw away unsaved input. A draft
 * that was typed in is registered with the leave guard.
 */
export function useServerDraft<T>(reloaded: T, fieldGroups?: Groups<NonNullable<T>>) {
  const groups = (fieldGroups ?? NO_GROUPS) as FieldGroups;
  const [typed, setTyped] = useState<Typed<T> | null>(null);
  const [settled, setSettled] = useState<Settled<T> | null>(null);
  const latest = useRef(reloaded);
  const typing = useRef(false);
  useLayoutEffect(() => { latest.current = reloaded; typing.current = typed !== null; });
  const current = settled && settled.over === json(reloaded) ? settled : null;
  if (settled && !current) {
    // The reload is here. Without an answer, how the server wrote down our own save is not somebody else's change.
    setSettled(null);
    if (!settled.answered) setTyped(now => now && { ...now, seen: reloaded });
  }
  const server = current ? current.value : reloaded;
  const value = shown(typed, server, groups);
  useUnsavedWork(typed !== null && differ(value, server));
  const set = useCallback((next: T | ((current: T) => T)) => setTyped(now => ({
    value: typeof next === "function" ? (next as (current: T) => T)(shown(now, server, groups)) : next, base: server, seen: seenAt(now, server, groups),
  })), [server, groups]);
  // With nothing typed, Discard lets go of a save the server has not confirmed by a reload.
  const reset = useCallback(() => { if (typing.current) setTyped(null); else setSettled(null); }, []);
  const saved = useCallback((sent: T, answer?: T) => {
    // A caller that awaited its reload already has the saved record: follow that.
    const loaded = answer === undefined && differ(reloaded, latest.current);
    setTyped(now => {
      const next = now && draftAfterSave(shown(now, server, groups), sent, answer);
      return next === null ? null : { value: next, base: answer ?? sent, seen: loaded ? latest.current : answer ?? sent };
    });
    const kept = answer ?? sent;
    setSettled(loaded || !differ(kept, latest.current) ? null : { value: kept, over: json(latest.current), answered: answer !== undefined });
  }, [reloaded, server, groups]);
  return { value, loaded: server, set, reset, saved, edited: typed !== null, changedElsewhere: typed !== null && conflicts(typed, server, groups) };
}
