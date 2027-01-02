import { ph, t } from "@lingui/core/macro";
import { currentSessionContext, type SessionContext } from "../../lib/api/sessionContext";
export type Toast = { id: number; message: string; tone: "success" | "error" | "info"; undo?: () => Promise<unknown>; undoKey?: string; busy?: boolean;
  action?: { label: string; onClick(): void } };
let nextId = 0;
let nextSession = 0;
const states = new Map<SessionContext, { session: number; rows: Toast[]; timers: Map<number, ReturnType<typeof setTimeout>> }>();
const state = (context = currentSessionContext()) => {
  if (!states.has(context)) states.set(context, { session: ++nextSession, rows: [], timers: new Map() });
  return states.get(context)!;
};
const listeners = new Set<() => void>();
const publish = () => listeners.forEach(listener => listener());
export const toastStore = {
  subscribe(listener: () => void) { listeners.add(listener); return () => { listeners.delete(listener); }; },
  snapshot: () => state().rows,
};

export const toastSession = () => state().session;
export function clearToasts(context = currentSessionContext()) {
  const value = state(context); value.session = ++nextSession;
  value.timers.forEach(clearTimeout); value.timers.clear();
  value.rows = []; publish();
}

/** A newer edit retires the older compensation for this resource. */
export function invalidateToastUndo(key: string) {
  state().rows = state().rows.map(row => row.undoKey === key ? { ...row, undo: undefined } : row);
  publish();
}

export function dismissToast(id: number, context = currentSessionContext()) {
  const value = state(context);
  if (value.rows.find(row => row.id === id)?.busy) return;
  clearTimeout(value.timers.get(id)); value.timers.delete(id);
  value.rows = value.rows.filter(row => row.id !== id); publish();
  durations.delete(id); held.delete(id);
}

const durations = new Map<number, number>();
const held = new Set<number>();
function schedule(id: number, ms: number) {
  const context = currentSessionContext();
  state(context).timers.set(id, setTimeout(() => { durations.delete(id); held.delete(id); dismissToast(id, context); }, ms));
}

/** Undo is an awaited compensating server call, supplied only by reversible actions. */
export function toast(message: string, options: { tone?: Toast["tone"]; undo?: Toast["undo"]; undoKey?: string; duration?: number; action?: Toast["action"] } = {}) {
  const id = ++nextId;
  state().rows = [...state().rows, { id, message, tone: options.tone ?? "success", undo: options.undo, undoKey: options.undoKey, action: options.action }]; publish();
  if (options.tone !== "error") { durations.set(id, options.duration ?? 8000); schedule(id, options.duration ?? 8000); }
  return id;
}

/** WCAG 2.2.1: a toast the pointer rests on, or that holds keyboard focus, does not time out
 *  (its Undo or action stays reachable). Releasing it restarts its full duration. */
export function holdToast(id: number) {
  const timer = state().timers.get(id);
  if (timer === undefined) return;
  clearTimeout(timer); state().timers.delete(id); held.add(id);
}

export function releaseToast(id: number) {
  if (!held.delete(id)) return;
  const row = state().rows.find(value => value.id === id);
  const ms = durations.get(id);
  if (!row || row.busy || row.tone === "error" || ms === undefined) return;
  schedule(id, ms);
}

export async function undoToast(id: number) {
  const row = state().rows.find(value => value.id === id);
  if (!row?.undo || row.busy) return;
  const startedIn = state().session;
  clearTimeout(state().timers.get(id)); state().timers.delete(id);
  state().rows = state().rows.map(value => value.id === id ? { ...value, busy: true } : value); publish();
  try {
    await row.undo();
    if (startedIn !== state().session) return;
    state().rows = state().rows.filter(value => value.id !== id); publish();
    toast(t`Action undone.`);
  } catch (error) {
    if (startedIn !== state().session) return;
    state().rows = state().rows.map(value => value.id === id ? { id, tone: "error", message: error instanceof Error ? t`Could not undo: ${ph({ errorMessage: error.message })}` : t`Could not undo. Please refresh and try again.` } : value);
    publish();
  }
}
