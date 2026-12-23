import { logout } from "../../lib/api";
import { readSession, removeStorage, writeSession } from "../../lib/safeStorage";

// The public desk is one browser tab on a shared tablet. Its path is kept for the tab, so every page reached from the
// desk still belongs to it (screens-09 F3). Closing the tab ends it.
const DESK_KEY = "spaceworks.public-desk";
const USED_KEY = "spaceworks.public-desk-used";
/** What a visitor leaves on the browser itself: shop cart and pickup, saved member card and loans, tracked print. */
const PERSONAL_PREFIXES = ["spaceworks.shop.", "spaceworks.offline-", "spaceworks.member-", "tinkerspace.printStatus."];
let resetting = false;

export const publicDeskPath = () => readSession(DESK_KEY);
export const markPublicDesk = (path: string) => { writeSession(DESK_KEY, path); };
export const publicDeskUsed = () => readSession(USED_KEY) === "1";
export const markPublicDeskUsed = () => { writeSession(USED_KEY, "1"); };

/** A page's "leave without saving?" question must not keep the last person's text on a shared screen. */
export function skipLeaveQuestionOnReset() {
  const skip = (event: BeforeUnloadEvent) => { if (resetting) event.stopImmediatePropagation(); };
  window.addEventListener("beforeunload", skip, true);
  return () => window.removeEventListener("beforeunload", skip, true);
}

/** Forget the last person at a shared screen: their sign-in, cart and half-typed forms, then show the desk again. */
export function resetPublicDesk() {
  const desk = publicDeskPath();
  return logout("person").catch(() => undefined).finally(() => {
    try {
      window.sessionStorage.clear();
      Object.keys(window.localStorage).filter(key => PERSONAL_PREFIXES.some(prefix => key.startsWith(prefix))).forEach(removeStorage);
    } catch { /* storage blocked */ }
    resetting = true;
    // A full load either way: nothing typed in this page survives it.
    if (desk && desk !== window.location.pathname) window.location.replace(desk);
    else window.location.reload();
  });
}
