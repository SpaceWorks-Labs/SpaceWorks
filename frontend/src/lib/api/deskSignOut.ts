import { readSession, readStorage, removeStorage, writeStorage } from "../safeStorage";

// A shared device never signs anyone back in by itself (decision 2243). The sign-in cookie is HttpOnly, so this page
// cannot delete it: until the server confirms the sign-out, this mark stops every tab from using the cookie. It lives in
// localStorage, so a reload, a restart or a second tab sees it too. Only the public desk sets it; a person's own phone never does.
export const DESK_KEY = "spaceworks.public-desk";
const PENDING_KEY = "spaceworks.desk-sign-out";
let held: string | null = null; // storage is full or blocked: at least this page stays locked
const listeners = new Set<() => void>();
const notify = () => { listeners.forEach(listener => listener()); };

/** The desk address to show again once the sign-out is confirmed; null when no sign-out is waiting. */
export const pendingDeskSignOut = (): string | null => readStorage(PENDING_KEY) || held;

/** Call before asking the server, so that a power cut in between still finds the mark. */
export function holdDeskSignOut(desk: string) {
  held = desk;
  writeStorage(PENDING_KEY, desk);
  notify();
}

/** Only a sign-out the server confirmed may call this. */
export function releaseDeskSignOut() {
  held = null;
  removeStorage(PENDING_KEY);
  notify();
}

/** The desk a sign-out of this tab belongs to; null on a person's own device. */
export const deskToSignOut = () => pendingDeskSignOut() ?? readSession(DESK_KEY);

export function subscribeDeskSignOut(listener: () => void) {
  const storage = (event: StorageEvent) => {
    if (event.key !== null && event.key !== PENDING_KEY) return;
    if (event.key === PENDING_KEY && !event.newValue) held = null; // another tab got the confirmation
    listener();
  };
  listeners.add(listener);
  window.addEventListener("storage", storage);
  return () => { listeners.delete(listener); window.removeEventListener("storage", storage); };
}
