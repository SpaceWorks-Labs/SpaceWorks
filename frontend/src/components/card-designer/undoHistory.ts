// Undo/redo shared by the card designer and the event badge designer (SPEC §10, parity item 13):
// whole-document snapshots (50 by default) and the same keyboard shortcuts everywhere --
// Ctrl/Cmd+Z undoes, Shift+Ctrl/Cmd+Z or Ctrl/Cmd+Y redoes -- ignored while typing in a field.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

export const HISTORY_LIMIT = 50;

export function undoShortcut(event: KeyboardEvent): "undo" | "redo" | null {
  const target = event.target as HTMLElement | null;
  if (target?.closest?.("input, textarea, select, [contenteditable='true']")) return null;
  if (!(event.metaKey || event.ctrlKey)) return null;
  const key = event.key.toLowerCase();
  if (key === "z") return event.shiftKey ? "redo" : "undo";
  return key === "y" ? "redo" : null;
}

const JOIN_MS = 1000;
/** A document path is compared this deep: side, layers, one layer, one of its settings. */
const PATH_DEPTH = 4;

/** Which setting an edit changed, e.g. "front.layers.0.text". An edit of several settings names them all. */
export function editedPath(before: unknown, after: unknown, depth = PATH_DEPTH): string {
  if (Object.is(before, after)) return "";
  const nested = (value: unknown): value is Record<string, unknown> => typeof value === "object" && value !== null;
  if (depth === 0 || !nested(before) || !nested(after) || Array.isArray(before) !== Array.isArray(after)
    || (Array.isArray(before) && Array.isArray(after) && before.length !== after.length)) return "*";
  return [...new Set([...Object.keys(before), ...Object.keys(after)])].sort()
    .map((key) => [key, editedPath(before[key], after[key], depth - 1)]).filter(([, path]) => path)
    .map(([key, path]) => `${key}.${path}`).join("|");
}

/**
 * Typing a line or dragging a colour sends one edit per letter or shade. Edits of the same setting that follow each
 * other within a second are ONE undo step (screens-06 F15). `reset` ends the run: undo, redo and every other action.
 */
export function useJoinedEdits() {
  const last = useRef<{ path: string; at: number } | null>(null);
  const joins = useCallback((before: unknown, after: unknown) => {
    const path = editedPath(before, after);
    const now = Date.now();
    const joined = last.current !== null && last.current.path === path && now - last.current.at < JOIN_MS;
    last.current = { path, at: now };
    return joined;
  }, []);
  const reset = useCallback(() => { last.current = null; }, []);
  return useMemo(() => ({ joins, reset }), [joins, reset]);
}

/** How an edit enters the history: its own step, no step, or joined with the edit just before it. */
export type RecordMode = boolean | "join";

/** History for a controlled value: call `record(previous)` before each change; `apply` sets the value. */
export function useUndoHistory<T>(current: T, apply: (value: T) => void, limit = HISTORY_LIMIT) {
  const [past, setPast] = useState<T[]>([]);
  const [future, setFuture] = useState<T[]>([]);
  const record = useCallback((previous: T) => {
    setPast((stack) => [...stack.slice(-(limit - 1)), previous]);
    setFuture([]);
  }, [limit]);
  // Stacks are read from state and changed outside updaters so StrictMode never pushes twice.
  const undo = useCallback(() => {
    const previous = past[past.length - 1];
    if (previous === undefined) return;
    setPast(past.slice(0, -1));
    setFuture([...future, current]);
    apply(previous);
  }, [past, future, current, apply]);
  const redo = useCallback(() => {
    const next = future[future.length - 1];
    if (next === undefined) return;
    setFuture(future.slice(0, -1));
    setPast([...past.slice(-(limit - 1)), current]);
    apply(next);
  }, [past, future, current, apply, limit]);
  return { record, undo, redo, canUndo: past.length > 0, canRedo: future.length > 0 };
}

/** Bind the shared shortcuts on the window while `enabled`. */
export function useUndoShortcuts(undo: () => void, redo: () => void, enabled = true) {
  const handlers = useRef({ undo, redo });
  handlers.current = { undo, redo };
  useEffect(() => {
    if (!enabled) return;
    function onKey(event: KeyboardEvent) {
      const action = undoShortcut(event);
      if (!action) return;
      event.preventDefault();
      handlers.current[action]();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [enabled]);
}
