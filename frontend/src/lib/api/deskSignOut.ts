import { readSession, readStorage, removeStorage, writeStorage } from "../safeStorage";

// A shared device never signs anyone back in by itself (decision 2243). The sign-in cookie is HttpOnly, so this page
// cannot delete it: until the server confirms the sign-out, this mark stops every tab from using the cookie. It lives in
// localStorage, so a reload, a restart or a second tab sees it too. Only the public desk sets it; a person's own phone never does.
export const DESK_KEY = "spaceworks.public-desk";
const PENDING_KEY = "spaceworks.desk-sign-out";
// "<number> <desk>" of the last confirmed sign-out. A page that the browser froze or kept in memory gets no `storage` event,
// and the mark above is gone again by then; the number still tells it that somebody was signed out since it was loaded.
const DONE_KEY = "spaceworks.desk-signed-out";
const doneAtLoad = readStorage(DONE_KEY);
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

/** The desk that signed somebody out after this page was loaded, or null. */
export function deskSignedOutSinceLoad(): string | null {
  const done = readStorage(DONE_KEY);
  return done && done !== doneAtLoad ? done.slice(done.indexOf(" ") + 1) : null;
}

/** Only a sign-out the server confirmed may call this. */
export function releaseDeskSignOut() {
  const desk = pendingDeskSignOut();
  if (desk) writeStorage(DONE_KEY, `${(Number.parseInt(readStorage(DONE_KEY), 10) || 0) + 1} ${desk}`);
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
  // Back from the browser's memory, or from a frozen tab: look again before the page is used.
  window.addEventListener("pageshow", listener);
  document.addEventListener("visibilitychange", listener);
  return () => {
    listeners.delete(listener);
    window.removeEventListener("storage", storage);
    window.removeEventListener("pageshow", listener);
    document.removeEventListener("visibilitychange", listener);
  };
}
