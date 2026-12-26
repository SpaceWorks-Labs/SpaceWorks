import { useSyncExternalStore } from "react";
import { logout } from "../../lib/api";
import { pendingDeskSignOut } from "../../lib/api/deskSignOut";
import type { SessionContext } from "../../lib/api/sessionContext";

type Waiting = { context: SessionContext; done?: () => void };
let waiting: Waiting | null = null;
const listeners = new Set<() => void>();
const set = (next: Waiting | null) => { waiting = next; listeners.forEach(listener => listener()); };
const subscribe = (listener: () => void) => { listeners.add(listener); return () => { listeners.delete(listener); }; };

/** The sign-out the server has not confirmed, or null. Only this page keeps it: a person's own device is never locked. */
export const useUnconfirmedSignOut = () => useSyncExternalStore(subscribe, () => waiting, () => null);

/**
 * The one way a "Sign out" button ends a session (screens-08-r4 F2). `clear` forgets this page's private data whatever
 * the server answers; `done` shows the ordinary signed-out page, and runs only once the server confirmed. Until then
 * SignOutGate says that the sign-in may still work, and offers Try again. Never rejects.
 */
export async function signOut(context: SessionContext, { clear, done }: { clear?: () => void | Promise<unknown>; done?: () => void } = {}) {
  let confirmed = true;
  try { await logout(context); } catch { confirmed = false; }
  await clear?.();
  if (confirmed) { set(null); done?.(); return; }
  // At a shared desk DeskSignOutGate already covers every tab and repeats the sign-out by itself (decision 2243).
  if (context === "person" && pendingDeskSignOut() !== null) return;
  set({ context, done });
}

/** Try again. False: still not confirmed. */
export async function retrySignOut(): Promise<boolean> {
  if (!waiting) return true;
  const { context, done } = waiting;
  try { await logout(context); } catch { return false; }
  set(null);
  done?.();
  return true;
}
