import { useEffect } from "react";

/**
 * Who holds typed work that is not saved yet (decision 2270). Editors register here through `useUnsavedWork`; the one
 * question before leaving is asked by `LeaveGuard`, which sits beside the routes. Outside the app's own router (a test
 * with a plain `MemoryRouter`) only closing or reloading the tab asks, because nothing there can hold a move.
 */
const editors = new Set<symbol>();
const listeners = new Set<() => void>();
const onUnload = (event: BeforeUnloadEvent) => { if (!leaveAgreed()) { event.preventDefault(); event.returnValue = ""; } };

function changed() {
  // Attached only while something is unsaved: an idle page keeps the browser's fast Back.
  if (editors.size) window.addEventListener("beforeunload", onUnload);
  else window.removeEventListener("beforeunload", onUnload);
  listeners.forEach(listener => listener());
}

export const hasUnsavedWork = () => editors.size > 0;
export function subscribeUnsavedWork(listener: () => void) {
  listeners.add(listener);
  return () => { listeners.delete(listener); };
}

/** Everything typed so far may be dropped without a question, because the session ended. */
export function releaseUnsavedWork() {
  if (!editors.size) return;
  editors.clear();
  changed();
}

/** Call in every editor: `dirty` is true while it holds input that leaving the page would lose. */
export function useUnsavedWork(dirty: boolean) {
  useEffect(() => {
    if (!dirty) return;
    const editor = Symbol("unsaved-editor");
    editors.add(editor); changed();
    return () => { if (editors.delete(editor)) changed(); };
  }, [dirty]);
}

/** For a small part of a screen, or below an early return, where a hook cannot go. */
export function UnsavedWork({ dirty }: { dirty: boolean }) {
  useUnsavedWork(dirty);
  return null;
}

// Long enough for `history.back()`, which moves a moment later; too short for the person to start another move.
const AGREED_MS = 500;
let agreedUntil = 0;
export const leaveAgreed = () => Date.now() < agreedUntil;
/** Call right before a move that needs no question: the person just answered this screen's own one, or the work was saved. */
export function agreeToLeave() { agreedUntil = Date.now() + AGREED_MS; }

// A query change on the same page is a question only when the person made the move (Back, Forward, a link, the settings
// menu). A page that rewrites its own address, for example a drawer that closes after its own question, never asks.
let personMoving = false;
export const isPersonMoving = () => personMoving;
/** Call right before a navigation the person asked for, in the same tick. */
export function markPersonMove() {
  personMoving = true;
  setTimeout(() => { personMoving = false; }, 0);
}

/** Query keys that filter, sort or page a list. Changing them keeps the editor on screen; any other key may swap it. */
const LIST_KEY = /(^|[._-])(q|search|page|ordering|sort|status|state|columns|density|lang)$|[a-z](Q|Page)$/;
type Place = { pathname: string; search: string };

/** Would this move take the editor off the screen? A change of only the hash never does. */
export function leavesEditor(from: Place, to: Place, byPerson: boolean): boolean {
  if (from.pathname !== to.pathname) return true;
  if (!byPerson || from.search === to.search) return false;
  const before = new URLSearchParams(from.search), after = new URLSearchParams(to.search);
  return [...new Set([...before.keys(), ...after.keys()])]
    .some(key => !LIST_KEY.test(key) && before.getAll(key).join("\0") !== after.getAll(key).join("\0"));
}
